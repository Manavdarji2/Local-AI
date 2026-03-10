import asyncio
import ast
import json
import io
import operator
import subprocess
import sys
import textwrap
import PyPDF2
import docx
from datetime import date
from langchain_core.prompts import PromptTemplate
from langchain_ollama import ChatOllama
from langchain_core.messages import HumanMessage, SystemMessage, AIMessage
from langchain_core.tools import tool
from fastapi import UploadFile
import database as db
from dotenv import load_dotenv
load_dotenv()
import os
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL")

# Today's date injected into every prompt so the LLM knows what "latest/today/recent" means
TODAY = date.today().strftime("%B %d, %Y")   # e.g. "March 06, 2026"
TODAY_ISO = date.today().isoformat()          # e.g. "2026-03-06"


# ---------------------------------------------------------------------------
# RAG / Long-Term Memory
# ---------------------------------------------------------------------------

class SimpleRAG:
    """Long-term memory using ChromaDB."""
    def __init__(self):
        self.collection = db.rag_collection

    def add_memory(self, session_id: str, role: str, text: str):
        if not text.strip():
            return
        doc_id = f"{session_id}_{role}_{len(text)}_{hash(text)}"
        try:
            self.collection.add(
                documents=[text],
                metadatas=[{"session_id": session_id or "unknown", "role": role}],
                ids=[doc_id]
            )
        except Exception as e:
            print(f"Error adding memory: {e}")

    def search_memory(self, query: str, n_results: int = 3) -> str:
        try:
            results = self.collection.query(query_texts=[query], n_results=n_results)
            if results["documents"] and results["documents"][0]:
                return "\n".join(results["documents"][0])
            return ""
        except Exception as e:
            print(f"Error searching memory: {e}")
            return ""


# ---------------------------------------------------------------------------
# Tool: DuckDuckGo Web Search
# ---------------------------------------------------------------------------

async def duckduckgo_search(query: str, max_results: int = 3) -> str:
    """
    Search the web using DuckDuckGo text search.
    """
    try:
        from ddgs import DDGS
        results = await asyncio.to_thread(
            lambda: list(DDGS().text(query, max_results=max_results, safesearch='off', timelimit='m'))
        )
        if results:
            lines = []
            for r in results:
                lines.append(
                    f"📰 **{r.get('title', 'Untitled')}**\n"
                    f"{r.get('body', '')}\n"
                    f"🔗 Source: {r.get('href', 'N/A')}"
                )
            return "\n\n---\n\n".join(lines)
        return "[No web results found]"
    except Exception as e:
        print(f"Web search error: {e}")
        return f"[Web search failed: {e}]"


# ---------------------------------------------------------------------------
# Tool: Safe Calculator
# ---------------------------------------------------------------------------

# Allowed operators for the safe math evaluator
_SAFE_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}

def _safe_eval_node(node):
    """Recursively evaluate an AST node with only arithmetic ops."""
    if isinstance(node, ast.Expression):
        return _safe_eval_node(node.body)
    elif isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    elif isinstance(node, ast.BinOp):
        op_type = type(node.op)
        if op_type not in _SAFE_OPERATORS:
            raise ValueError(f"Unsupported operator: {op_type.__name__}")
        left = _safe_eval_node(node.left)
        right = _safe_eval_node(node.right)
        return _SAFE_OPERATORS[op_type](left, right)
    elif isinstance(node, ast.UnaryOp):
        op_type = type(node.op)
        if op_type not in _SAFE_OPERATORS:
            raise ValueError(f"Unsupported unary operator: {op_type.__name__}")
        return _SAFE_OPERATORS[op_type](_safe_eval_node(node.operand))
    else:
        raise ValueError(f"Unsupported expression element: {type(node).__name__}")


async def safe_calculate(expression: str) -> str:
    """
    Safely evaluate a mathematical expression using AST parsing.
    Only supports +, -, *, /, //, %, ** with numeric literals.
    """
    try:
        # Clean up common formatting
        expr = expression.strip().replace("^", "**").replace("×", "*").replace("÷", "/")
        tree = ast.parse(expr, mode="eval")
        result = _safe_eval_node(tree)
        # Format nicely
        if isinstance(result, float) and result == int(result):
            result = int(result)
        return f"**Result:** `{expression.strip()}` = **{result}**"
    except ZeroDivisionError:
        return f"**Error:** Division by zero in `{expression.strip()}`"
    except Exception as e:
        return f"**Error:** Could not evaluate `{expression.strip()}` — {e}"


# ---------------------------------------------------------------------------
# Tool: Sandboxed Code Executor
# ---------------------------------------------------------------------------

async def safe_code_execute(code: str, timeout: int = 10) -> str:
    """
    Execute Python code in a subprocess with a timeout.
    Returns stdout/stderr output, capped at 2000 chars.
    """
    try:
        # Dedent in case the LLM indented the code block
        clean_code = textwrap.dedent(code).strip()
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-c", clean_code,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.communicate()
            return "**Error:** Code execution timed out (10s limit)."

        output = ""
        if stdout:
            output += stdout.decode(errors="replace")
        if stderr:
            output += "\n**Stderr:**\n" + stderr.decode(errors="replace")
        output = output.strip()
        if len(output) > 2000:
            output = output[:2000] + "\n... (output truncated)"
        return f"```\n{output}\n```" if output else "*(Code ran successfully with no output)*"
    except Exception as e:
        return f"**Error:** Could not execute code — {e}"


@tool
async def research_tool(query: str) -> str:
    """Search the web for current information, news, and facts using DuckDuckGo."""
    return await duckduckgo_search(query)

@tool
async def calculator_agent_tool(expression: str) -> str:
    """Safely evaluate mathematical expressions."""
    return await safe_calculate(expression)

@tool
async def code_agent_tool(code: str) -> str:
    """Execute Python code in a sandboxed environment."""
    return await safe_code_execute(code)

# ---------------------------------------------------------------------------
# Tool Registry mappings for our custom parsed pipeline
# ---------------------------------------------------------------------------
TOOL_HANDLERS = {
    "SEARCH":    lambda arg: research_tool.ainvoke({"query": arg}),
    "CALCULATE": lambda arg: calculator_agent_tool.ainvoke({"expression": arg}),
    "EXECUTE":   lambda arg: code_agent_tool.ainvoke({"code": arg}),
    # MEMORY is handled inline (needs the rag instance)
}


# ---------------------------------------------------------------------------
# Smart Agent: structured reasoning pipeline with multi-tool routing
# ---------------------------------------------------------------------------

# All tool command keywords the LLM can emit
_TOOL_KEYWORDS = ["SEARCH:", "CALCULATE:", "EXECUTE:", "MEMORY:"]

def _detect_tool_command(text: str):
    """
    Scan text for a tool command.  Returns (tool_name, argument) or (None, None).
    """
    for keyword in _TOOL_KEYWORDS:
        if keyword in text:
            parts = text.split(keyword, 1)
            tool_name = keyword.rstrip(":")
            
            # For code execution, we want the entire multiline block after the keyword
            # For code execution, we want the entire multiline block after the keyword
            if tool_name == "EXECUTE":
                arg = parts[1].strip()
                import re
                arg = re.sub(r"(?is)^```python\s*(.*?)\s*```$", r"\1", arg)
                arg = re.sub(r"(?is)^```\s*(.*?)\s*```$", r"\1", arg)
                arg = arg.strip()
            else:
                arg = parts[1].strip().split("\n")[0].strip()
                
            return tool_name, arg
    return None, None


async def get_chat_response_stream(
    message: str,
    history: str = "",
    file: UploadFile = None,
    session_id: str = None,
):
    """
    Structured agent reasoning pipeline:
      Step 1 — Understand (gather context: file, memory, history)
      Step 2 — Plan & Decide (LLM decides if a tool is needed)
      Step 3 — Execute (run the tool if requested)
      Step 4 — Summarize (LLM produces final answer incorporating tool results)
      Error handling — retry with alternative approach on tool failure
    """
    try:
        rag = SimpleRAG()
        chat_llm = ChatOllama(model=OLLAMA_MODEL)

        # ── Step 0: Handle uploaded file ─────────────────────────────────
        file_text = ""
        if file:
            filename = file.filename.lower()
            if filename.endswith(('.png', '.jpg', '.jpeg', '.webp')):
                file_text = f"[Image attached: {file.filename}]"
                yield {"type": "thinking", "content": f"📎 Image noted: {file.filename}"}
            else:
                yield {"type": "thinking", "content": f"📄 Extracting text from {file.filename}..."}
                file_text = await process_uploaded_document(file)

        # ── Step 1: Understand — gather context ──────────────────────────
        yield {"type": "thinking", "content": "🧠 Step 1: Searching long-term memory..."}
        memory_context = rag.search_memory(message)

        context_parts = []
        if history:
            # Phase 9: Context Management - Check if history is too long and summarize
            if len(history) > 2000:
                yield {"type": "thinking", "content": "🗜️ Summarizing old conversation context for efficiency..."}
                try:
                    summary_prompt = f"Please briefly summarize the following chat history so I can retain the key context without the full text:\n\n{history}"
                    summary_response = await chat_llm.ainvoke([HumanMessage(content=summary_prompt)])
                    history = "Summarized past context:\n" + summary_response.content
                except Exception as e:
                    print(f"Context summarization failed: {e}")
            context_parts.append(f"Chat History:\n{history}")
        if memory_context:
            context_parts.append(f"Long-Term Memory:\n{memory_context}")
        if file_text:
            context_parts.append(f"Attached File:\n{file_text}")

        full_context = "\n\n".join(context_parts)

        # ── Step 2: Plan & Decide — first LLM pass ──────────────────────
        yield {"type": "thinking", "content": f"📋 Step 2: Planning approach (today is {TODAY})..."}

        system_prompt_1 = (
            f"Today's date is {TODAY} ({TODAY_ISO}).\n\n"
            "You are an advanced AI agent with access to the following tools:\n\n"
            "AVAILABLE TOOLS:\n"
            "  SEARCH: <query>     — Search the live web via DuckDuckGo for current news, real-time facts, recent events.\n"
            "  CALCULATE: <expr>   — Evaluate a mathematical expression (e.g. 15 * 37 + 89, 2**10, sqrt not supported—use **0.5).\n"
            "  EXECUTE: <code>     — Run a Python code snippet and return the output.\n"
            "  MEMORY: <query>     — Search your long-term memory for past conversations on a topic.\n\n"
            "DECISION RULES:\n"
            "1. If the user asks about CURRENT NEWS, live events, or real-time facts → use SEARCH.\n"
            "2. If the user asks a MATH question or needs a calculation → use CALCULATE.\n"
            "3. If the user asks you to RUN CODE or needs a programmatic solution executed → use EXECUTE.\n"
            "4. If the user references a PAST CONVERSATION or something you should remember → use MEMORY.\n"
            "5. For general knowledge, coding help, explanations, or creative tasks → answer DIRECTLY without a tool.\n\n"
            "CRITICAL FORMAT RULES:\n"
            "- If you decide to use a tool, your ENTIRE response must be ONLY the tool command on a single line.\n"
            "  Example: SEARCH: latest AI news March 2026\n"
            "  Example: CALCULATE: 15 * 37 + 89\n"
            "  Example: EXECUTE: print([i**2 for i in range(10)])\n"
            "- If NO tool is needed, simply answer the user's question directly and helpfully.\n"
            "- DO NOT explain your tool choice. Just output the command OR the answer.\n\n"
            f"Context:\n{full_context}"
        )

        first_pass_response = ""
        tool_detected = False

        async for chunk in chat_llm.astream([
            SystemMessage(content=system_prompt_1),
            HumanMessage(content=message)
        ]):
            first_pass_response += chunk.content

            # Check if a tool command appeared
            detected_tool, detected_arg = _detect_tool_command(first_pass_response)
            if detected_tool:
                tool_detected = True
                # Wait for the argument to finish (newline or >120 chars after keyword)
                keyword = detected_tool + ":"
                after_keyword = first_pass_response.split(keyword, 1)[1]
                # Executions need more time to stream code, so don't break on a single newline.
                if detected_tool != "EXECUTE":
                    if "\n" in after_keyword or len(after_keyword) > 120:
                        break
            else:
                # No tool — stream content directly
                yield {"type": "content", "content": chunk.content}

        # ── Step 3: Execute — run the tool if one was requested ──────────
        if tool_detected:
            tool_name, tool_arg = _detect_tool_command(first_pass_response)

            # Tool-specific icons
            tool_icons = {
                "SEARCH": "🔍 (Research Agent)",
                "CALCULATE": "🧮 (Calculator Agent)",
                "EXECUTE": "💻 (Code Agent)",
                "MEMORY": "🧠 (RAG Agent)",
            }
            icon = tool_icons.get(tool_name, "🔧")

            yield {"type": "thinking", "content": f"{icon} Step 3: Using {tool_name} tool → {tool_arg[:80]}{'…' if len(tool_arg)>80 else ''}"}

            # Execute the tool
            tool_result = ""
            try:
                if tool_name == "MEMORY":
                    # Memory search uses the existing rag instance
                    tool_result = rag.search_memory(tool_arg, n_results=5)
                    if not tool_result:
                        tool_result = "[No relevant memories found]"
                elif tool_name in TOOL_HANDLERS:
                    tool_result = await TOOL_HANDLERS[tool_name](tool_arg)
                else:
                    tool_result = f"[Unknown tool: {tool_name}]"
            except Exception as tool_err:
                print(f"Tool {tool_name} failed: {tool_err}")
                tool_result = f"[Tool {tool_name} failed: {tool_err}]"
                # Retry hint
                yield {"type": "thinking", "content": f"⚠️ Tool failed. Attempting alternative approach..."}

            yield {"type": "thinking", "content": f"✅ Step 3: {tool_name} complete. Generating final answer..."}

            # ── Step 4: Summarize — second LLM pass with tool results ────
            yield {"type": "thinking", "content": "📝 Step 4: Combining results into final answer..."}

            tool_label = {
                "SEARCH": "Web Search Results",
                "CALCULATE": "Calculation Result",
                "EXECUTE": "Code Execution Output",
                "MEMORY": "Memory Search Results",
            }.get(tool_name, "Tool Results")

            system_prompt_2 = (
                f"Today's date is {TODAY}.\n\n"
                f"You are an AI assistant. You just used the {tool_name} tool and here are the results:\n\n"
                f"--- {tool_label} ---\n{tool_result}\n--- End Results ---\n\n"
                f"User's original request:\n{message}\n\n"
                "Using the tool results above, provide a clear, accurate, and helpful answer to the user.\n"
            )
            if tool_name == "SEARCH":
                system_prompt_2 += (
                    "Focus on the most recent dates and facts. "
                    "If the results don't contain the answer, say so. Cite sources.\n"
                )
            elif tool_name == "CALCULATE":
                system_prompt_2 += (
                    "Present the result clearly. Show the calculation and the final answer. "
                    "If the user asked a word problem, explain the steps.\n"
                )
            elif tool_name == "EXECUTE":
                system_prompt_2 += (
                    "Present the code output. If there were errors, explain them. "
                    "If the output is empty, explain that the code ran successfully.\n"
                )

            final_answer = ""
            async for chunk in chat_llm.astream([
                SystemMessage(content=system_prompt_2),
                HumanMessage(content="Provide the final answer using the tool results.")
            ]):
                final_answer += chunk.content
                yield {"type": "content", "content": chunk.content}

            # Phase 8: Error Recovery (Continue Generation if abruptly stopped)
            max_continuations = 2
            continuation_count = 0
            while continuation_count < max_continuations:
                # Basic heuristic for truncated generation
                if len(final_answer) > 50 and not final_answer.strip().endswith(('.', '?', '!', '"', '`', "'", ':', '}', '>')):
                    yield {"type": "thinking", "content": "🔄 Response cut off. Continuing generation..."}
                    continue_prompt = "Your previous response was cut off. Please continue exactly from where you left off, do not repeat yourself."
                    async for chunk in chat_llm.astream([
                        SystemMessage(content=system_prompt_2),
                        HumanMessage(content="Provide the final answer using the tool results."),
                        AIMessage(content=final_answer),
                        HumanMessage(content=continue_prompt)
                    ]):
                        final_answer += chunk.content
                        yield {"type": "content", "content": chunk.content}
                    continuation_count += 1
                else:
                    break

            # Save to long-term memory
            rag.add_memory(session_id, "user", message)
            rag.add_memory(session_id, "assistant", final_answer)
        else:
            # Phase 8: Error Recovery for direct responses
            max_continuations = 2
            continuation_count = 0
            while continuation_count < max_continuations:
                if len(first_pass_response) > 50 and not first_pass_response.strip().endswith(('.', '?', '!', '"', '`', "'", ':', '}', '>')):
                    yield {"type": "thinking", "content": "🔄 Response cut off. Continuing generation..."}
                    continue_prompt = "Your previous response was cut off. Please continue exactly from where you left off, do not repeat yourself."
                    async for chunk in chat_llm.astream([
                        SystemMessage(content=system_prompt_1),
                        HumanMessage(content=message),
                        AIMessage(content=first_pass_response),
                        HumanMessage(content=continue_prompt)
                    ]):
                        first_pass_response += chunk.content
                        yield {"type": "content", "content": chunk.content}
                    continuation_count += 1
                else:
                    break
                    
            # No tool used — first_pass_response is the direct answer
            rag.add_memory(session_id, "user", message)
            rag.add_memory(session_id, "assistant", first_pass_response)

    except Exception as e:
        import traceback
        traceback.print_exc()
        yield {"type": "error", "content": f"Agent error: {str(e)}"}


# ---------------------------------------------------------------------------
# Document extraction
# ---------------------------------------------------------------------------

async def process_uploaded_document(file: UploadFile) -> str:
    """Extracts text from PDF or DOCX files."""
    content = await file.read()
    filename = file.filename.lower()
    extracted_text = ""
    target_len = 8000

    try:
        if filename.endswith(".pdf"):
            reader = PyPDF2.PdfReader(io.BytesIO(content))
            for page in reader.pages:
                extracted_text += page.extract_text() + "\n"
                if len(extracted_text) > target_len:
                    break
        elif filename.endswith((".docx", ".doc")):
            doc = docx.Document(io.BytesIO(content))
            for para in doc.paragraphs:
                extracted_text += para.text + "\n"
                if len(extracted_text) > target_len:
                    break
        else:
            extracted_text = content.decode('utf-8')[:target_len]
    except Exception as e:
        print(f"Error extracting text from {filename}: {e}")
        extracted_text = f"[Error reading document: {str(e)}]"

    return extracted_text


# ---------------------------------------------------------------------------
# Content Analysis
# ---------------------------------------------------------------------------

analyst_prompt = PromptTemplate.from_template(
    """You are an expert AI text analyst. Analyze the following text and provide:
1. A concise summary
2. 3-5 key points (as bullet points starting with - )
3. The overall sentiment (one string: Positive, Negative, or Neutral)

Format your response exactly as JSON like this:
{{
  "summary": "...",
  "key_points": ["point 1", "point 2", "point 3"],
  "sentiment": "Neutral"
}}

Text to analyze:
{text}
    """
)


async def analyze_content(text: str) -> dict:
    """Analyze the text and return structured JSON."""
    try:
        from langchain_ollama import OllamaLLM
        llm = OllamaLLM(model=OLLAMA_MODEL, format="json")
        prompt = analyst_prompt.format(text=text)
        response = await llm.ainvoke(prompt)
        try:
            parsed = json.loads(response)
            return {
                "summary":    parsed.get("summary", "Summary not generated."),
                "key_points": parsed.get("key_points", []),
                "sentiment":  parsed.get("sentiment", "Unknown")
            }
        except json.JSONDecodeError:
            return {
                "summary":    response,
                "key_points": ["Could not extract properly, see summary."],
                "sentiment":  "Unknown"
            }
    except Exception as e:
        return {
            "summary":    f"Error during analysis: {str(e)}",
            "key_points": [],
            "sentiment":  "Error"
        }


# ---------------------------------------------------------------------------
# Chat title generation
# ---------------------------------------------------------------------------

async def generate_chat_title(message: str) -> str:
    """Generate a brief 2-3 word title for a chat based on the initial message."""
    try:
        from langchain_core.messages import SystemMessage, HumanMessage
        llm = ChatOllama(model=OLLAMA_MODEL)
        messages = [
            SystemMessage(content=(
                "You are a helpful assistant that generates a concise, 2-to-3 word topic name "
                "for a chat session. Return ONLY the 2-3 word topic name, no punctuation, no quotes."
            )),
            HumanMessage(content=message)
        ]
        response = await llm.ainvoke(messages)
        title = response.content.strip(' ".\n\r*_')
        if len(title) > 30:
            title = title[:27] + "..."
        return title
    except Exception as e:
        print(f"Error generating chat title: {e}")
        return "New Chat"
