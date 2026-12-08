FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
RUN git clone --depth 1 https://github.com/FoundationAgents/OpenManus /srv/OpenManus
RUN pip install --no-cache-dir "pydantic~=2.10.6" "openai~=1.66.3" "tenacity~=9.0.0" "pyyaml~=6.0.2" "loguru~=0.7.3" "structlog>=24.1.0,<26.0.0" numpy "fastapi~=0.115.11" "uvicorn~=0.34.0" "tiktoken~=0.9.0" "html2text~=2024.2.26" "aiofiles~=24.1.0" "requests~=2.32.3" "beautifulsoup4~=4.13.3" "googlesearch-python~=1.3.0" "baidusearch~=1.0.3" "duckduckgo_search~=7.5.3" "docker~=7.1.0" "boto3~=1.37.18" "mcp~=1.5.0" "httpx>=0.27.0" "pillow>=10.4,<11" "unidiff~=0.7.5" pandas daytona
RUN printf '%s\n' "from app.tool.base import BaseTool" "from app.tool.bash import Bash" "from app.tool.create_chat_completion import CreateChatCompletion" "from app.tool.planning import PlanningTool" "from app.tool.str_replace_editor import StrReplaceEditor" "from app.tool.terminate import Terminate" "from app.tool.tool_collection import ToolCollection" "from app.tool.web_search import WebSearch" > /srv/OpenManus/app/tool/__init__.py
COPY app.py /srv/OpenManus/arabic_app.py
WORKDIR /srv/OpenManus
ENV PORT=10000
CMD ["sh", "-c", "uvicorn arabic_app:api --host 0.0.0.0 --port ${PORT}"]
