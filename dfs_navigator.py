"""
DFS Website Navigator

A depth-first search based website navigation tool that:
1. Uses Gemini to identify clickable elements and input boxes
2. Explores the website using DFS algorithm
3. Detects errors on each page
4. Records all user interactions in structured JSON format
"""

import asyncio
import base64
import io
import json
import logging
import os
import signal
import traceback
import hashlib
from datetime import datetime
from typing import Optional
from dataclasses import dataclass, field, asdict

import imagehash
from PIL import Image
from computer import Computer, VMProviderType
from dotenv import load_dotenv
from google import genai
from google.genai import types

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@dataclass
class UIElement:
    """Represents a clickable element or input box on the page."""
    element_id: str
    element_type: str  # "button", "link", "input", "dropdown", etc.
    description: str
    coordinates: Optional[dict] = None  # {"x": int, "y": int}
    input_value: Optional[str] = None  # For input boxes


@dataclass 
class PageState:
    """Represents the current state of a page."""
    state_id: str
    url: str
    screenshot_hash: str
    perceptual_hash: Optional[str] = None  # Perceptual hash for similarity comparison
    elements: list[UIElement] = field(default_factory=list)
    has_error: bool = False
    error_description: Optional[str] = None


@dataclass
class UserAction:
    """Represents a single user action."""
    action_id: str
    action_type: str  # "click", "input", "scroll", etc.
    target_element: Optional[UIElement] = None
    input_value: Optional[str] = None
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class InteractionPath:
    """Records a sequence of user actions and resulting states."""
    path_id: str
    actions: list[UserAction] = field(default_factory=list)
    states: list[str] = field(default_factory=list)  # List of state_ids
    led_to_error: bool = False
    error_details: Optional[str] = None


@dataclass
class NavigationResult:
    """Final result of the DFS navigation."""
    start_url: str
    total_states_visited: int
    total_actions_taken: int
    errors_found: list[dict] = field(default_factory=list)
    all_paths: list[InteractionPath] = field(default_factory=list)
    all_states: dict = field(default_factory=dict)


class DFSNavigator:
    """DFS-based website navigator using Gemini for UI analysis."""
    
    # Similarity threshold for perceptual hash comparison
    # Lower value = more strict matching (0 = exact match)
    # Typical values: 5-15 for "same page", higher for more tolerance
    SIMILARITY_THRESHOLD = 10
    
    def __init__(self, computer, gemini_client, max_depth: int = 5, max_actions_per_page: int = 10):
        self.computer = computer
        self.gemini_client = gemini_client
        self.max_depth = max_depth
        self.max_actions_per_page = max_actions_per_page
        
        # State tracking
        self.visited_states: set[str] = set()
        self.all_states: dict[str, PageState] = {}
        self.state_hashes: dict[str, imagehash.ImageHash] = {}  # state_id -> perceptual hash
        self.all_paths: list[InteractionPath] = []
        self.errors_found: list[dict] = []
        self.action_counter = 0
        self.state_counter = 0
        
        # Current navigation path
        self.current_path: list[UserAction] = []
        self.current_state_path: list[str] = []
        
    def _generate_state_id(self) -> str:
        """Generate a unique state ID."""
        self.state_counter += 1
        return f"state_{self.state_counter}"
    
    def _generate_action_id(self) -> str:
        """Generate a unique action ID."""
        self.action_counter += 1
        return f"action_{self.action_counter}"
    
    def _compute_screenshot_hash(self, screenshot: bytes) -> str:
        """Compute a MD5 hash of the screenshot for exact comparison."""
        return hashlib.md5(screenshot).hexdigest()[:16]
    
    def _compute_perceptual_hash(self, screenshot: bytes) -> imagehash.ImageHash:
        """
        Compute a perceptual hash of the screenshot for similarity comparison.
        Uses pHash (perceptual hash) which is robust to minor visual changes.
        """
        image = Image.open(io.BytesIO(screenshot))
        # Use pHash for better perceptual similarity detection
        return imagehash.phash(image)
    
    def _find_similar_state(self, screenshot: bytes) -> Optional[PageState]:
        """
        Find an existing state that is visually similar to the current screenshot.
        Uses perceptual hashing for fast image similarity comparison.
        
        Returns:
            PageState if a similar state exists, None otherwise
        """
        current_hash = self._compute_perceptual_hash(screenshot)
        
        for state_id, stored_hash in self.state_hashes.items():
            # Calculate Hamming distance between hashes
            distance = current_hash - stored_hash
            
            logger.debug(f"   Comparing with {state_id}: distance={distance}")
            
            if distance <= self.SIMILARITY_THRESHOLD:
                logger.info(f"   🔄 Found similar state: {state_id} (distance={distance})")
                return self.all_states[state_id]
        
        return None
    
    async def _take_screenshot(self) -> bytes:
        """Take a screenshot of the current page."""
        return await self.computer.interface.screenshot()
    
    async def _analyze_page_with_gemini(self, screenshot: bytes) -> dict:
        """
        Use Gemini to analyze the page and identify:
        1. Clickable elements (buttons, links, etc.)
        2. Input boxes
        3. Any errors on the page
        """
        screenshot_base64 = base64.b64encode(screenshot).decode("utf-8")
        
        prompt = """Analyze this website screenshot and provide a structured JSON response with the following information:

{
    "page_description": "Brief description of what this page is",
    "has_error": true/false,
    "error_description": "If there's an error, describe it. Null if no error.",
    "clickable_elements": [
        {
            "id": "unique_id",
            "type": "button|link|menu_item|tab|checkbox|radio|dropdown",
            "description": "What this element does/says",
            "approximate_location": "top-left|top-center|top-right|center-left|center|center-right|bottom-left|bottom-center|bottom-right",
            "priority": 1-10 (10 = most important to test)
        }
    ],
    "input_elements": [
        {
            "id": "unique_id", 
            "type": "text|password|email|search|textarea|number",
            "placeholder_or_label": "What the input is for",
            "approximate_location": "location description",
            "suggested_test_value": "A reasonable test value to enter"
        }
    ]
}

Focus on:
- All visible buttons, links, navigation items
- Form inputs and text fields
- Error messages, alerts, or warning banners
- Modal dialogs or popups

Prioritize elements that are likely to navigate to new pages or reveal new content.
Return ONLY valid JSON, no additional text."""

        try:
            response = self.gemini_client.models.generate_content(
                model="gemini-3-pro-preview",
                contents=[
                    {
                        "inline_data": {
                            "mime_type": "image/png",
                            "data": screenshot_base64,
                        }
                    },
                    prompt
                ],
            )
            
            # Parse JSON from response
            response_text = response.text.strip()
            # Remove markdown code blocks if present
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.startswith("```"):
                response_text = response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            
            return json.loads(response_text.strip())
            
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse Gemini response as JSON: {e}")
            logger.error(f"Response was: {response.text}")
            return {
                "page_description": "Unable to parse page",
                "has_error": False,
                "error_description": None,
                "clickable_elements": [],
                "input_elements": []
            }
        except Exception as e:
            logger.error(f"Error analyzing page with Gemini: {e}")
            return {
                "page_description": "Error analyzing page",
                "has_error": False,
                "error_description": None,
                "clickable_elements": [],
                "input_elements": []
            }
    
    async def _get_element_coordinates(self, screenshot: bytes, element_description: str) -> Optional[dict]:
        """Use Gemini to get precise coordinates for an element."""
        screenshot_base64 = base64.b64encode(screenshot).decode("utf-8")
        
        prompt = f"""Look at this screenshot and find the element described as: "{element_description}"

Return ONLY a JSON object with the x,y pixel coordinates of the CENTER of this element:
{{"x": <number>, "y": <number>}}

If the element is not visible or cannot be found, return:
{{"x": null, "y": null}}

Return ONLY the JSON, no other text."""

        try:
            response = self.gemini_client.models.generate_content(
                model="gemini-flash-latest",
                contents=[
                    {
                        "inline_data": {
                            "mime_type": "image/png", 
                            "data": screenshot_base64,
                        }
                    },
                    prompt
                ],
            )
            
            response_text = response.text.strip()
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.startswith("```"):
                response_text = response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
                
            coords = json.loads(response_text.strip())
            if coords.get("x") is not None and coords.get("y") is not None:
                return coords
            return None
            
        except Exception as e:
            logger.error(f"Error getting element coordinates: {e}")
            return None
    
    async def _perform_click(self, x: int, y: int) -> bool:
        """Perform a left click at the specified coordinates."""
        try:
            await self.computer.interface.left_click(x, y)
            await asyncio.sleep(2.5)  # Wait for page to respond
            return True
        except Exception as e:
            logger.error(f"Error performing click at ({x}, {y}): {e}")
            return False
    
    async def _perform_input(self, x: int, y: int, text: str) -> bool:
        """Click on an input field and type text."""
        try:
            await self.computer.interface.left_click(x, y)
            await asyncio.sleep(1)
            await self.computer.interface.type_text(text)
            await asyncio.sleep(2)  # Wait after typing
            return True
        except Exception as e:
            logger.error(f"Error performing input at ({x}, {y}): {e}")
            return False
    
    async def _go_back(self) -> bool:
        """Navigate back in browser history."""
        try:
            await self.computer.interface.hotkey("alt", "Left")
            await asyncio.sleep(2.5)  # Wait for page to load
            return True
        except Exception as e:
            logger.error(f"Error going back: {e}")
            return False
    
    async def _capture_current_state(self) -> PageState:
        """Capture and analyze the current page state."""
        screenshot = await self._take_screenshot()
        screenshot_hash = self._compute_screenshot_hash(screenshot)
        
        logger.info(f"📸 Checking for similar existing states...")
        
        # Check if we've seen a similar state before using perceptual hashing
        similar_state = self._find_similar_state(screenshot)
        if similar_state is not None:
            logger.info(f"   ✅ Found existing similar state: {similar_state.state_id}")
            return similar_state
        
        logger.info(f"   🆕 No similar state found, analyzing new state...")
        
        # Analyze with Gemini
        analysis = await self._analyze_page_with_gemini(screenshot)
        
        # Create UI elements from analysis
        elements = []
        for elem in analysis.get("clickable_elements", []):
            elements.append(UIElement(
                element_id=elem.get("id", f"elem_{len(elements)}"),
                element_type=elem.get("type", "unknown"),
                description=elem.get("description", ""),
                coordinates=None
            ))
        
        for elem in analysis.get("input_elements", []):
            elements.append(UIElement(
                element_id=elem.get("id", f"input_{len(elements)}"),
                element_type=f"input_{elem.get('type', 'text')}",
                description=elem.get("placeholder_or_label", ""),
                input_value=elem.get("suggested_test_value", "test")
            ))
        
        # Compute perceptual hash for this state
        perceptual_hash = self._compute_perceptual_hash(screenshot)
        
        # Create state
        state = PageState(
            state_id=self._generate_state_id(),
            url="",  # We'll update this if available
            screenshot_hash=screenshot_hash,
            perceptual_hash=str(perceptual_hash),
            elements=elements,
            has_error=analysis.get("has_error", False),
            error_description=analysis.get("error_description")
        )
        
        # Save screenshot
        screenshot_path = f"screenshots/{state.state_id}.png"
        os.makedirs("screenshots", exist_ok=True)
        with open(screenshot_path, "wb") as f:
            f.write(screenshot)
        
        # Store state and its perceptual hash
        self.all_states[state.state_id] = state
        self.state_hashes[state.state_id] = perceptual_hash
        
        logger.info(f"   💾 Saved new state: {state.state_id} (pHash: {perceptual_hash})")
        
        # Record error if found
        if state.has_error:
            self.errors_found.append({
                "state_id": state.state_id,
                "error_description": state.error_description,
                "path_to_error": [asdict(action) for action in self.current_path],
                "screenshot_path": screenshot_path
            })
            logger.warning(f"🚨 Error detected: {state.error_description}")
        
        return state
    
    async def _dfs_explore(self, depth: int = 0) -> None:
        """
        Perform DFS exploration of the website.
        
        At each state:
        1. Capture current state
        2. Check for errors
        3. For each clickable element:
           a. Click it
           b. Recursively explore
           c. Go back
        """
        logger.info(f"{'='*60}")
        logger.info(f"🔄 DFS_EXPLORE called at depth={depth}")
        logger.info(f"   Current path length: {len(self.current_path)}")
        logger.info(f"   Current state path: {self.current_state_path}")
        logger.info(f"   Total visited states: {len(self.visited_states)}")
        logger.info(f"   Total actions taken: {self.action_counter}")
        
        if depth >= self.max_depth:
            logger.info(f"🛑 Max depth {self.max_depth} reached, backtracking...")
            return
        
        # Capture current state
        logger.info(f"📸 Capturing current state...")
        state = await self._capture_current_state()
        logger.info(f"   State captured: {state.state_id}")
        logger.info(f"   Screenshot hash: {state.screenshot_hash}")
        logger.info(f"   Has error: {state.has_error}")
        logger.info(f"   Elements found: {len(state.elements)}")
        
        if state.state_id in self.visited_states:
            logger.info(f"⏭️ State {state.state_id} already visited, skipping...")
            return
        
        self.visited_states.add(state.state_id)
        self.current_state_path.append(state.state_id)
        logger.info(f"✅ Added state {state.state_id} to visited states")
        
        logger.info(f"📍 Exploring state {state.state_id} at depth {depth}")
        logger.info(f"   Found {len(state.elements)} interactive elements:")
        for i, elem in enumerate(state.elements):
            logger.info(f"      {i+1}. [{elem.element_type}] {elem.description}")
        
        if state.has_error:
            logger.warning(f"🚨 ERROR DETECTED on page!")
            logger.warning(f"   Error description: {state.error_description}")
            logger.info(f"   🛑 Stopping exploration due to error")
            logger.info(f"   Path to error: {[a.target_element.description if a.target_element else 'N/A' for a in self.current_path]}")
            self.current_state_path.pop()
            return
        
        # Get screenshot for coordinate detection
        logger.info(f"📷 Taking screenshot for coordinate detection...")
        screenshot = await self._take_screenshot()
        logger.info(f"   Screenshot taken successfully")
        
        # Explore each element (limit to prevent explosion)
        elements_to_explore = state.elements[:self.max_actions_per_page]
        logger.info(f"🎯 Will explore {len(elements_to_explore)} elements (max per page: {self.max_actions_per_page})")
        
        for idx, element in enumerate(elements_to_explore):
            logger.info(f"\n{'─'*40}")
            logger.info(f"🔍 Processing element {idx+1}/{len(elements_to_explore)}")
            logger.info(f"   Type: {element.element_type}")
            logger.info(f"   Description: {element.description}")
            logger.info(f"   Input value: {element.input_value}")
            
            # Get coordinates for the element
            logger.info(f"   📍 Getting coordinates from Gemini...")
            coords = await self._get_element_coordinates(screenshot, element.description)
            
            if coords is None:
                logger.info(f"   ⏭️ SKIPPING - couldn't locate element")
                continue
            
            logger.info(f"   ✅ Coordinates found: x={coords['x']}, y={coords['y']}")
            element.coordinates = coords
            
            # Create action record
            action = UserAction(
                action_id=self._generate_action_id(),
                action_type="input" if element.element_type.startswith("input") else "click",
                target_element=element,
                input_value=element.input_value if element.element_type.startswith("input") else None
            )
            
            logger.info(f"   📝 Created action: {action.action_id}")
            logger.info(f"   🖱️ Action type: {action.action_type}")
            logger.info(f"   🎯 Target: '{element.description}' at ({coords['x']}, {coords['y']})")
            
            # Perform the action
            self.current_path.append(action)
            logger.info(f"   📋 Added to current path (length now: {len(self.current_path)})")
            
            if element.element_type.startswith("input"):
                logger.info(f"   ⌨️ Performing INPUT action with value: '{element.input_value or 'test'}'")
                success = await self._perform_input(coords["x"], coords["y"], element.input_value or "test")
            else:
                logger.info(f"   🖱️ Performing CLICK action...")
                success = await self._perform_click(coords["x"], coords["y"])
            
            logger.info(f"   {'✅ Action succeeded' if success else '❌ Action failed'}")
            
            if success:
                # Recursively explore the new state
                logger.info(f"   🔄 Recursing into depth {depth + 1}...")
                await self._dfs_explore(depth + 1)
                logger.info(f"   🔙 Returned from depth {depth + 1}")
                
                # Go back to previous state
                logger.info(f"   ⬅️ Going back to previous state...")
                await self._go_back()
                logger.info(f"   ✅ Back navigation complete")
                
                # Wait and re-take screenshot for next iteration
                logger.info(f"   ⏳ Waiting for page to stabilize...")
                await asyncio.sleep(2)
                logger.info(f"   📷 Retaking screenshot for next element...")
                screenshot = await self._take_screenshot()
                logger.info(f"   ✅ Screenshot updated")
            
            self.current_path.pop()
            logger.info(f"   📋 Removed action from path (length now: {len(self.current_path)})")
        
        self.current_state_path.pop()
        logger.info(f"✅ Finished exploring state {state.state_id}")
        logger.info(f"{'='*60}\n")
    
    async def navigate(self, start_url: str) -> NavigationResult:
        """
        Start DFS navigation from the given URL.
        
        Args:
            start_url: The URL to start navigation from
            
        Returns:
            NavigationResult with all collected data
        """
        logger.info(f"🚀 Starting DFS navigation from: {start_url}")
        
        
        # Navigate to start URL
        await self.computer.interface.open(start_url)
        await asyncio.sleep(2)
        
        # Maximize browser window for better screenshots (Linux)
        window_id = await self.computer.interface.get_current_window_id()
        await self.computer.interface.maximize_window(window_id)

        await self.computer.interface.press_key("F11")
        await asyncio.sleep(2)
        
        # Begin DFS exploration
        await self._dfs_explore(depth=0)
        
        # Create final result
        result = NavigationResult(
            start_url=start_url,
            total_states_visited=len(self.visited_states),
            total_actions_taken=self.action_counter,
            errors_found=self.errors_found,
            all_paths=self.all_paths,
            all_states={k: asdict(v) for k, v in self.all_states.items()}
        )
        # Close the browser window after navigation is finished
        await self.computer.interface.hotkey("alt", "F4")
        await asyncio.sleep(1)
        return result


def handle_sigint(sig, frame):
    print("\n\n⛔ Execution interrupted by user. Saving results...")
    exit(0)


async def run_dfs_navigation(website_url: str, max_depth: int = 5, max_actions_per_page: int = 10):
    """
    Main function to run DFS navigation on a website.
    """
    try:
        async with Computer(
            os_type="linux",
            provider_type=VMProviderType.CLOUD,
            name="s-linux-xqeus53j",
            api_key=os.environ["CUA_API_KEY"],
            verbosity=logging.INFO,
        ) as computer:
            
            # Initialize Gemini client
            gemini_client = genai.Client(vertexai=True)
            
            # Create navigator
            navigator = DFSNavigator(
                computer=computer,
                gemini_client=gemini_client,
                max_depth=max_depth,
                max_actions_per_page=max_actions_per_page
            )
            
            # Run navigation
            result = await navigator.navigate(website_url)
            
            # Save results to JSON
            output_file = "navigation_results.json"
            with open(output_file, "w") as f:
                json.dump(asdict(result), f, indent=2, default=str)
            
            # Print summary
            print("\n" + "="*60)
            print("📊 DFS NAVIGATION COMPLETE")
            print("="*60)
            print(f"\n🌐 Start URL: {result.start_url}")
            print(f"📍 Total states visited: {result.total_states_visited}")
            print(f"🖱️ Total actions taken: {result.total_actions_taken}")
            print(f"🚨 Errors found: {len(result.errors_found)}")
            
            if result.errors_found:
                print("\n" + "-"*40)
                print("⚠️ ERRORS DETECTED:")
                print("-"*40)
                for i, error in enumerate(result.errors_found, 1):
                    print(f"\n  Error {i}:")
                    print(f"    State: {error['state_id']}")
                    print(f"    Description: {error['error_description']}")
                    print(f"    Screenshot: {error['screenshot_path']}")
                    print(f"    Path to error ({len(error['path_to_error'])} actions):")
                    for j, action in enumerate(error['path_to_error']):
                        target = action.get('target_element', {})
                        desc = target.get('description', 'Unknown') if target else 'Unknown'
                        print(f"      {j+1}. {action['action_type']}: {desc}")
            
            print(f"\n💾 Full results saved to: {output_file}")
            print(f"📸 Screenshots saved to: screenshots/")
            
            return result
            
    except Exception as e:
        logger.error(f"Error in DFS navigation: {e}")
        traceback.print_exc()
        raise


def main():
    try:
        load_dotenv()
        
        # Validate required environment variables
        required_vars = [
            "GOOGLE_CLOUD_PROJECT",
            "GOOGLE_APPLICATION_CREDENTIALS",
            "CUA_API_KEY",
        ]
        
        missing_vars = [var for var in required_vars if not os.environ.get(var)]
        if missing_vars:
            raise RuntimeError(
                f"Missing required environment variables: {', '.join(missing_vars)}\n"
                f"Please check your .env file and ensure all keys are set."
            )
        
        signal.signal(signal.SIGINT, handle_sigint)
        
        # Get website URL from user
        print("="*60)
        print("🔍 DFS Website Navigator")
        print("="*60)
        print("\nThis tool will explore a website using depth-first search,")
        print("identify clickable elements and input boxes, and detect errors.\n")
        
        website_url = input("Enter the website URL to explore: ").strip()
        if not website_url:
            website_url = "https://quarks.art"
            print(f"Using default: {website_url}")
        
        max_depth = input("Enter max exploration depth (default: 3): ").strip()
        max_depth = int(max_depth) if max_depth else 3
        
        max_actions = input("Enter max actions per page (default: 5): ").strip()
        max_actions = int(max_actions) if max_actions else 5
        
        print(f"\n🚀 Starting DFS navigation...")
        print(f"   URL: {website_url}")
        print(f"   Max depth: {max_depth}")
        print(f"   Max actions per page: {max_actions}\n")
        
        asyncio.run(run_dfs_navigation(
            website_url=website_url,
            max_depth=max_depth,
            max_actions_per_page=max_actions
        ))
        
    except KeyboardInterrupt:
        print("\n\n⛔ Interrupted by user")
    except Exception as e:
        logger.error(f"Error running DFS navigation: {e}")
        traceback.print_exc()


if __name__ == "__main__":
    main()
