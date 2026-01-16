from fastmcp import Client
import logging

logger = logging.getLogger(__name__)
logger.info("Initializing MCP client")

mcp_client = Client("http://localhost:3333")
logger.info("MCP client initialized successfully")
