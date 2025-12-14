import asyncio
import logging
import os
import signal
import traceback

from agent import ComputerAgent
from computer import Computer, VMProviderType
from dotenv import load_dotenv

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def handle_sigint(sig, frame):
    print("\n\nExecution interrupted by user. Exiting gracefully...")
    exit(0)

async def complex_ui_navigation():
    """
    Demonstrate Gemini 3's exceptional UI grounding capabilities
    with complex, multi-step navigation tasks.
    """
    try:
        async with Computer(
            os_type="windows",
            provider_type=VMProviderType.CLOUD,
            name=os.environ["CUA_SANDBOX_NAME"],
            api_key=os.environ["CUA_API_KEY"],
            verbosity=logging.INFO,
        ) as computer:

            agent = ComputerAgent(
                # Use OmniParser with Gemini 3 Pro for optimal GUI grounding
                model="omniparser+vertex_ai/gemini-3-pro-preview",
                tools=[computer],
                only_n_most_recent_images=3,
                verbosity=logging.INFO,
                trajectory_dir="trajectories",
                use_prompt_caching=False,
                max_trajectory_budget=5.0,
                # Gemini 3-specific parameters
                thinking_level="high",  # Enables deeper reasoning (vs "low")
                media_resolution="high",  # High-resolution image processing (vs "low" or "medium")
            )

            # Complex GUI grounding tasks inspired by ScreenSpot-Pro benchmark
            # These test precise element location in professional UIs
            tasks = [
                # Task 1: GitHub repository navigation
                {
                    "instruction": (
                        "Go to github.com/trycua/cua. "
                        "Find and click on the 'Issues' tab. "
                        "Then locate and click on the search box within the issues page "
                        "(not the global GitHub search). "
                        "Type 'omniparser' and press Enter."
                    ),
                    "description": "Tests precise UI element distinction in a complex interface",
                }, 

                # Task 2: Search for and install Visual Studio Code
                {
                    "instruction": (
                        "Open your system's app store (e.g., Microsoft Store). "
                        "Search for 'Visual Studio Code'. "
                        "In the search results, select 'Visual Studio Code'. "
                        "Click on 'Install' or 'Get' to begin the installation. "
                        "If prompted, accept any permissions or confirm the installation. "
                        "Wait for Visual Studio Code to finish installing."
                    ),
                    "description": "Tests the ability to search for an application and complete its installation through a step-by-step app store workflow.",
                },
            ]

            history = []

            for i, task_info in enumerate(tasks, 1):
                task = task_info["instruction"]
                print(f"\n{'='*60}")
                print(f"[Task {i}/{len(tasks)}] {task_info['description']}")
                print(f"{'='*60}")
                print(f"\nInstruction: {task}\n")

                # Add user message to history
                history.append({"role": "user", "content": task})

                # Run agent with conversation history
                async for result in agent.run(history, stream=False):
                    history += result.get("output", [])

                    # Print output for debugging
                    for item in result.get("output", []):
                        if item.get("type") == "message":
                            content = item.get("content", [])
                            for content_part in content:
                                if content_part.get("text"):
                                    logger.info(f"Agent: {content_part.get('text')}")
                        elif item.get("type") == "computer_call":
                            action = item.get("action", {})
                            action_type = action.get("type", "")
                            logger.debug(f"Computer Action: {action_type}")

                print(f"\n✅ Task {i}/{len(tasks)} completed")

            print("\n🎉 All complex UI navigation tasks completed successfully!")

    except Exception as e:
        logger.error(f"Error in complex_ui_navigation: {e}")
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

        asyncio.run(complex_ui_navigation())

    except Exception as e:
        logger.error(f"Error running automation: {e}")
        traceback.print_exc()

if __name__ == "__main__":
    main()