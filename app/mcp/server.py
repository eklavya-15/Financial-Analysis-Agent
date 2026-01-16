from fastmcp import FastMCP
from app.mcp.tools.stocks import get_stock_quote, get_balance_sheet
import logging

logger = logging.getLogger(__name__)
logger.info("Initializing MCP server")

mcp = FastMCP("Financial Tools")
logger.info("FastMCP instance created")

mcp.add_tool(get_stock_quote)
logger.info("Added get_stock_quote tool")
mcp.add_tool(get_balance_sheet)
logger.info("Added get_balance_sheet tool")

if __name__ == "__main__":
    logger.info("Starting MCP server on localhost:3333")
    mcp.run(host="localhost", port=3333)
