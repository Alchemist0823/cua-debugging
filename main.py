import os
import asyncio
from dotenv import load_dotenv
from computer import Computer
from agent import ComputerAgent

load_dotenv()

async def main():
    api_key = os.getenv("CUA_API_KEY")
    sandbox_name = os.getenv("CUA_SANDBOX_NAME")

    # Initialize cloud computer
    computer = Computer(
        name=sandbox_name,
        api_key=api_key,
        provider_type="cloud",
        os_type="windows"
    )

    # Initialize agent with Claude
    agent = ComputerAgent(
        model="cua/anthropic/claude-sonnet-4.5",
        tools=[computer],
        only_n_most_recent_images=3
    )

    # Run agent with task
    messages = [{"role": "user", "content": "Navigate to example.com and take a screenshot"}]

    async for result in agent.run(messages):
        print(result)

if __name__ == "__main__":
    asyncio.run(main())
