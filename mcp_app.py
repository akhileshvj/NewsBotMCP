import streamlit as st
import asyncio
import os
import sys
from dotenv import load_dotenv # Import dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

# --- Load Environment Variables ---
load_dotenv() # This reads the .env file

# --- Page Configuration ---
st.set_page_config(page_title="Gemini MCP Chatbot", page_icon="♊")
st.title("♊ NewsBOT Gemini + Tavily (MCP)")
st.caption("Using Google Gemini 2.5 Pro & Python MCP Server")

# --- Sidebar & Key Management ---
with st.sidebar:
    st.header("Setup")

    # 1. Try to get Google Key from .env, otherwise ask user
    if os.getenv("GOOGLE_API_KEY"):
        google_api_key = os.getenv("GOOGLE_API_KEY")
        st.success("✅ Google API Key loaded")
    else:
        google_api_key = st.text_input("Google API Key", type="password")

    # 2. Try to get Tavily Key from .env, otherwise ask user
    if os.getenv("TAVILY_API_KEY"):
        tavily_key = os.getenv("TAVILY_API_KEY")
        st.success("✅ Tavily API Key loaded")
    else:
        tavily_key = st.text_input("Tavily API Key", type="password")

    # Validation
    if not google_api_key or not tavily_key:
        st.warning("Please configure your API keys to continue.")
        st.stop()

# --- Core Logic ---
async def run_chat_with_mcp(user_query, chat_history):
    # Define Server (Pure Python)
    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mcp_server_tavily"],
        env={"TAVILY_API_KEY": tavily_key, "PATH": os.environ["PATH"]}
    )

    try:
        async with stdio_client(server_params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()

                # Discover Tools
                tools_list = await session.list_tools()

                # Format Tools for Gemini
                gemini_tools = [{
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.inputSchema
                } for t in tools_list.tools]

                # Initialize Gemini
                llm = ChatGoogleGenerativeAI(
                    model="gemini-2.5-pro",
                    google_api_key=google_api_key,
                    temperature=0
                )

                # Bind tools
                llm_with_tools = llm.bind_tools(gemini_tools)

                # Prepare History
                messages = [
                               SystemMessage(content="""
                               You are a dedicated News Assistant. Your ONLY purpose is to provide up-to-date news using the search tool.

                               1. ALWAYS use the search tool to find the latest information.
                               2. If a user asks about medical symptoms, personal advice, or general knowledge (like "what is a cat"), you must REFUSE to answer.
                               3. Reply: "I am a News Bot only. I cannot assist with personal or general queries."
                               """),
                           ] + chat_history + [HumanMessage(content=user_query)]

                # First LLM Call
                ai_msg = llm_with_tools.invoke(messages)

                # Check for Tool Calls
                if ai_msg.tool_calls:
                    messages.append(ai_msg)

                    for tool_call in ai_msg.tool_calls:
                        tool_name = tool_call["name"]
                        tool_args = tool_call["args"]

                        st.toast(f"♊ Gemini: Searching for '{tool_args.get('query', '...')}'")

                        # Execute via MCP
                        mcp_result = await session.call_tool(tool_name, tool_args)
                        tool_output = mcp_result.content[0].text

                        # Append result
                        messages.append(ToolMessage(
                            content=tool_output,
                            tool_call_id=tool_call["id"],
                            name=tool_name
                        ))

                    # Final Answer
                    final_response = llm_with_tools.invoke(messages).content
                else:
                    final_response = ai_msg.content

                return final_response

    except FileNotFoundError:
        return "Error: Could not find 'mcp-server-tavily'. Please run `pip install mcp-tavily`."
    except Exception as e:
        return f"Error: {str(e)}"

# --- Chat Interface ---
if "messages" not in st.session_state:
    st.session_state.messages = []

for msg in st.session_state.messages:
    role = "user" if isinstance(msg, HumanMessage) else "assistant"
    with st.chat_message(role):
        st.write(msg.content)

if user_input := st.chat_input("Ask Gemini about the news..."):
    st.session_state.messages.append(HumanMessage(content=user_input))
    with st.chat_message("user"):
        st.write(user_input)

    with st.chat_message("assistant"):
        with st.spinner("Gemini is thinking..."):
            response_text = asyncio.run(run_chat_with_mcp(user_input, st.session_state.messages[:-1]))
            st.write(response_text)
            st.session_state.messages.append(AIMessage(content=response_text))
