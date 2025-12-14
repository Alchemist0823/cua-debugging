import asyncio
import base64
import io
import json
import logging
import os
import signal
import traceback

from agent import ComputerAgent
from computer import Computer, VMProviderType
from dotenv import load_dotenv
from google import genai
from PIL import Image
from som import OmniParser

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def handle_sigint(sig, frame):
    print("\n\nExecution interrupted by user. Exiting gracefully...")
    exit(0)


def serialize_result(obj):
    """Recursively serialize objects to JSON-compatible format."""
    if hasattr(obj, '__dict__'):
        return {k: serialize_result(v) for k, v in vars(obj).items() 
                if not k.startswith('_') and not callable(v)}
    elif isinstance(obj, (list, tuple)):
        return [serialize_result(item) for item in obj]
    elif isinstance(obj, dict):
        return {k: serialize_result(v) for k, v in obj.items()}
    elif hasattr(obj, 'tolist'):  # numpy arrays
        return obj.tolist()
    else:
        try:
            json.dumps(obj)
            return obj
        except (TypeError, ValueError):
            return str(obj)


def parse_screenshot_with_omniparser(screenshot: bytes) -> dict:
    """
    Parse a screenshot using OmniParser and return the results.
    
    Args:
        screenshot: Screenshot as bytes
        
    Returns:
        dict with 'result', 'annotated_image', and 'elements_data'
    """
    # Parse the screenshot using OmniParser
    parser = OmniParser()
    result = parser.parse(
        screenshot,
        box_threshold=0.3,
        iou_threshold=0.1,
        use_ocr=True,
    )

    # Print detected elements
    print(f"\n📊 Detected {len(result.elements)} UI elements:")
    for element in result.elements:
        print(f"  - ID: {element.id}, Type: {element.type}, Confidence: {element.confidence:.2f}")

    # Save entire result to JSON file
    result_data = serialize_result(result)
    with open("parse_result.json", "w") as f:
        json.dump(result_data, f, indent=2)
    print(f"\n💾 Parse result saved to parse_result.json")

    # Convert base64 annotated image to PIL Image
    image_data = base64.b64decode(result.annotated_image_base64)
    annotated_image = Image.open(io.BytesIO(image_data))
    
    # Save the annotated image
    annotated_image.save("annotated_screenshot.png")
    print(f"\n📸 Annotated screenshot saved to annotated_screenshot.png")
    
    # Show the image on screen
    annotated_image.show()

    return {
        "result": result,
        "annotated_image": annotated_image,
        "result_data": result_data,
    }


async def ui_navigation(website_url: str):
    """
    Navigate to a website using Gemini 3's UI grounding capabilities.
    """
    try:
        async with Computer(
            os_type="windows",
            provider_type=VMProviderType.CLOUD,
            name=os.environ["CUA_SANDBOX_NAME"],
            api_key=os.environ["CUA_API_KEY"],
            verbosity=logging.INFO,
        ) as computer:

            # agent = ComputerAgent(
            #     # Use OmniParser with Gemini 3 Pro for optimal GUI grounding
            #     model="omniparser+vertex_ai/gemini-3-pro-preview",
            #     tools=[computer],
            #     only_n_most_recent_images=3,
            #     verbosity=logging.INFO,
            #     trajectory_dir="trajectories",
            #     use_prompt_caching=False,
            #     max_trajectory_budget=5.0,
            #     # Gemini 3-specific parameters
            #     thinking_level="high",  # Enables deeper reasoning (vs "low")
            #     media_resolution="high",  # High-resolution image processing (vs "low" or "medium")
            # )

            await computer.interface.open(website_url)

            # Full screen the browser using F11
            await computer.interface.press_key("f11")

            # Take a screenshot
            screenshot = await computer.interface.screenshot()

            # Parse screenshot with OmniParser
            # parse_result = parse_screenshot_with_omniparser(screenshot)

            # Send screenshot to Gemini 3 for website analysis
            print("\n🤖 Analyzing website with Gemini 3...")
            
            # Convert screenshot to base64 for Gemini
            screenshot_base64 = base64.b64encode(screenshot).decode("utf-8")
            
            # Initialize Gemini client
            gemini_client = genai.Client(vertexai=True)
            
            # Send to Gemini 3 for analysis
            response = gemini_client.models.generate_content(
                model="gemini-3-pro-preview",
                contents=[
                    {
                        "inline_data": {
                            "mime_type": "image/png",
                            "data": screenshot_base64,
                        }
                    },
                    """Analyze this website screenshot and provide:
1. The purpose of this website (what is it for?)
2. A list of actions a user can perform on this page

Be concise and specific based on what you see in the screenshot."""
                ],
            )
            
            # Print Gemini's analysis
            analysis = response.text
            print(f"\n📝 Gemini 3 Website Analysis:\n{analysis}")
            
            # Save analysis to file
            with open("website_analysis.txt", "w") as f:
                f.write(analysis)
            print(f"\n💾 Analysis saved to website_analysis.txt")

            print("\n✅ Task completed")

    except Exception as e:
        logger.error(f"Error in ui_navigation: {e}")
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
            "CUA_SANDBOX_NAME",
        ]

        missing_vars = [var for var in required_vars if not os.environ.get(var)]
        if missing_vars:
            raise RuntimeError(
                f"Missing required environment variables: {', '.join(missing_vars)}\n"
                f"Please check your .env file and ensure all keys are set.\n"
                f"See the setup guide for details on configuring Vertex AI credentials."
            )

        signal.signal(signal.SIGINT, handle_sigint)

        # # Get task from user input
        # print("Enter the website you want to navigate to:")
        # website_url = input("> ").strip()
        
        # if not website_url:
        #     print("No website provided. Exiting.")
        #     return
        website_url = "https://quarks.art"

        asyncio.run(ui_navigation(website_url))

    except Exception as e:
        logger.error(f"Error running automation: {e}")
        traceback.print_exc()

if __name__ == "__main__":
    main()
