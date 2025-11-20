import os
import argparse
import json
import sys
import requests
from typing import Optional
import asyncio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

# API Configuration
API_KEY = os.getenv("API_KEY")
API_URL = os.getenv("API_URL")

class MCPServer:
    def __init__(self, name, command, args=None, env=None):
        self.name = name
        self.command = command
        self.args = args or []
        self.env = env or {}
        self.session = None
        self.stdio_context = None
        self.capabilities = None

# this function is about asynchronously setting up a client-server communication session
    async def initialize(self):
        params = StdioServerParameters(
            command=self.command,
            args=self.args,
            env={**os.environ, **self.env}
        )
        self.stdio_context = stdio_client(params)
        read, write = await self.stdio_context.__aenter__()
        self.session = ClientSession(read, write)
        await self.session.__aenter__()
        self.capabilities = await self.session.initialize()

    async def list_tools(self):
        if not self.session:
            raise RuntimeError("MCP server not initialized")
        tools_response = await self.session.list_tools()
        tools = []
        for item in tools_response:
            if isinstance(item, tuple) and item[0] == 'tools':
                for tool in item[1]:
                    tools.append(tool)
        return tools

    async def execute_tool(self, tool_name, arguments):
        if not self.session:
            raise RuntimeError("MCP server not initialized")
        return await self.session.call_tool(tool_name, arguments)

    async def cleanup(self):
        if self.session:
            await self.session.__aexit__(None, None, None)
            self.session = None
        if self.stdio_context:
            await self.stdio_context.__aexit__(None, None, None)
            self.stdio_context = None

async def setup_mcp_servers():
    # Prompt user for GitHub token if not set in environment
    github_token = os.getenv("GITHUB_PERSONAL_ACCESS_TOKEN")
    if not github_token:
        github_token = input("Enter your GitHub Personal Access Token: ").strip()

    github_server = MCPServer(
        name="github",
        command="npx",
        args=["-y", "@modelcontextprotocol/server-github"],
        env={
            "GITHUB_PERSONAL_ACCESS_TOKEN": github_token
        }
    )
    puppeteer_server = MCPServer(
        name="puppeteer",
        command="npx",
        args=["-y", "@modelcontextprotocol/server-puppeteer"],
        env={}
    )
    memoryServer = MCPServer(
        name="memory",
        command="npx",
        args=["-y", "@modelcontextprotocol/server-memory"],
        env={}
    )  

    fileSystem_server = MCPServer(
    name="filesystem",
    command="npx",
    args=[
        "-y",
        "@modelcontextprotocol/server-filesystem",
        "C:\\Users\\thvelk\\OneDrive - IFS\\Projects\\MCP-Experiment"
    ],
    env={}
)
    weather_server = MCPServer(
    name="weather",
    command=sys.executable,
    args=[
        "C:/Users/thvelk/OneDrive - IFS/Projects/MCP_Server/weather.py"
    ],
    env={}
)
#     system_info_server = MCPServer(
#     name="system_info",
#     command=sys.executable,
#     args=[
#         "C:/Users/thvelk/OneDrive - IFS/Projects/MCP_Server_system_info/main.py"
#     ],
#     env={}
# )
     
    await github_server.initialize()
    await puppeteer_server.initialize()
    await memoryServer.initialize()
    await fileSystem_server.initialize()
    await weather_server.initialize()
    #await system_info_server.initialize()
    return [github_server, puppeteer_server, memoryServer, fileSystem_server, weather_server]

async def get_tools_description(servers):
    descriptions = []
    for server in servers:
        tools = await server.list_tools()
        for tool in tools:
            desc = f"Tool: {tool.name}\nDescription: {tool.description}\n"
            descriptions.append(desc)
    return "\n".join(descriptions)


async def handle_llm_response(llm_response, servers):
    try:
        tool_call = json.loads(llm_response)
        if "tool" in tool_call and "arguments" in tool_call:
            for server in servers:
                tools = await server.list_tools()
                if any(t.name == tool_call["tool"] for t in tools):
                    result = await server.execute_tool(tool_call["tool"], tool_call["arguments"])
                    return f"Tool execution result: {result}"
            return "No server found with the requested tool."
        return llm_response
    except json.JSONDecodeError:
        return llm_response
    

class Chatbot:
    def __init__(self, system_prompt: Optional[str] = None, conversation_history: bool = True):
        """
        Initialize the chatbot
        
        Args:
            system_prompt: Optional system prompt to set the behavior of the model
            conversation_history: Whether to maintain conversation history
        """
        self.conversation_history = []
        if system_prompt and system_prompt.strip():
            self.conversation_history.append({"role": "system", "content": system_prompt})
        self.maintain_history = conversation_history
    
    def get_response(self, message: str) -> str:
        """
        Get a response from the API
        
        Args:
            message: User's message
            
        Returns:
            The model's response text
        """
        # Add user message to history
        self.conversation_history.append({"role": "user", "content": message})
        
        # Prepare headers
        headers = {
            "Authorization": f"Bearer {API_KEY}",
            "Content-Type": "application/json"
        }
        
        # Prepare request data
        data = {
            "messages": self.conversation_history
        }
        
        try:
            # Send request to API
            response = requests.post(API_URL, json=data, headers=headers)
            
            # Check if request was successful
            if response.status_code == 200:
                try:
                    response_data = response.json()
                    assistant_message = response_data.get("choices", [{}])[0].get("message", {})
                    content = assistant_message.get("content", "")
                    
                    # Add assistant response to history if we're maintaining history
                    if self.maintain_history:
                        self.conversation_history.append({"role": "assistant", "content": content})
                    
                    return content
                except json.JSONDecodeError:
                    return "Error: Unable to parse API response"
            else:
                return f"Error: HTTP {response.status_code} - {response.text}"
        except requests.exceptions.RequestException as e:
            return f"Connection error: {str(e)}"
    
    def reset_conversation(self) -> None:
        """Reset the conversation history"""
        system_prompt = None
        
        # Preserve system prompt if it exists
        if self.conversation_history and self.conversation_history[0]["role"] == "system":
            system_prompt = self.conversation_history[0]["content"]
        
        self.conversation_history = []
        
        if system_prompt:
            self.conversation_history.append({"role": "system", "content": system_prompt})

async def main():
    """Main function to run the CLI chatbot with MCP integration"""
    # Set up argument parser
    parser = argparse.ArgumentParser(description="CLI Chatbot with API Integration and MCP Tools")
    parser.add_argument("--system", "-s", type=str, help="System prompt to guide model behavior")
    parser.add_argument("--no-history", "-n", action="store_true", help="Don't maintain conversation history")
    parser.add_argument("--file", "-f", type=str, help="Load prompt from file")
    parser.add_argument("--prompt", "-p", type=str, help="Single message to send without entering interactive mode")
    args = parser.parse_args()

    # Load system prompt from file if specified
    system_prompt = args.system
    if args.file:
        try:
            with open(args.file, 'r') as file:
                system_prompt = file.read().strip()
        except Exception as e:
            print(f"Error reading file: {str(e)}")
            return

    # Initialize MCP servers and get tool descriptions
    servers = await setup_mcp_servers()
    try:
        tools_description = await get_tools_description(servers)
        if system_prompt:
            system_prompt = system_prompt + "\n\nAvailable tools:\n" + tools_description
        else:
            system_prompt = "Available tools:\n" + tools_description

        # Initialize chatbot
        chatbot = Chatbot(system_prompt=system_prompt, conversation_history=not args.no_history)

        # Single prompt mode
        if args.prompt:
            bot_reply = chatbot.get_response(args.prompt)
            result = await handle_llm_response(bot_reply, servers)
            print(result)
            return

        # Interactive mode
        print("Welcome to the CLI Chatbot with MCP! Type 'exit' to quit, 'reset' to clear history.")
        print("-------------------------------------------------------------")

        while True:
            try:
                user_input = input("\nYou: ")

                # Check for exit command
                if user_input.lower() in ["exit", "quit"]:
                    print("\nBot: Goodbye!")
                    break

                # Check for reset command
                if user_input.lower() == "reset":
                    chatbot.reset_conversation()
                    print("\nBot: Conversation history has been reset.")
                    continue

                # Get and display bot response
                bot_reply = chatbot.get_response(user_input)
                result = await handle_llm_response(bot_reply, servers)
                print(f"\nBot: {result}")

            except KeyboardInterrupt:
                print("\n\nBot: Exiting due to keyboard interrupt.")
                break
            except Exception as e:
                print(f"\nAn error occurred: {str(e)}")
    finally:
        # Clean up MCP servers
        for server in servers:
            await server.cleanup()

if __name__ == "__main__":
    asyncio.run(main())