# Financial Analysis Agent

A comprehensive financial analysis agent designed to automate financial data retrieval, analysis, and reporting.

## Features

- **Quantitative Analysis**: Retrieve and analyze financial data from various sources.
- **News Sentiment Analysis**: Fetch and analyze news sentiment for financial instruments.
- **Report Synthesis**: Generate comprehensive financial reports.
- **Validation**: Ensure the accuracy and logical consistency of the analysis.

## Project Structure

```
├── README.md
├── pyproject.toml
├── .env.example
│
├── app/
│   ├── main.py                # Entry point (API / CLI trigger)
│   ├── config.py              # Env + settings
│   ├── state/
│   │   ├── schema.py          # AgentState (TypedDict / Pydantic)
│   │   ├── store.py           # Save/load state (SQLite / Redis)
│   │
│   ├── router/
│   │   ├── intent_router.py   # Decide which analysts to run
│   │
│   ├── agents/
│   │   ├── quant_agent.py     # Financial data + calculations
│   │   ├── news_agent.py      # News + sentiment
│   │   ├── synthesizer.py     # Final report writer
│   │   ├── critic.py          # Numeric + logical validation
│   │
│   ├── mcp/
│   │   ├── server.py          # MCP server (Yahoo Finance, indicators)
│   │   ├── tools/
│   │   │   ├── stocks.py
│   │   │   ├── indicators.py
│   │
│   ├── ui/
│   │   ├── app.py             # Streamlit / CLI human-in-loop
│
│   └── utils/
│       ├── llm.py             # OpenAI client wrapper
│       ├── logger.py
│
└── tests/
```

## Setup

1. Clone the repository:
   ```bash
   git clone <repository-url>
   cd financial-analysis-agent
   ```

2. Install dependencies:
   ```bash
   pip install -e .
   ```

3. Set up environment variables:
   ```bash
   cp .env.example .env
   # Edit .env with your configuration
   ```

4. Run the application:
   ```bash
   python -m app.main
   ```

## Configuration

Refer to `.env.example` for required environment variables.

## Usage

- **CLI**: Run the agent via the command line for batch processing.
- **API**: Use the provided API endpoints for integration with other services.
- **UI**: Launch the Streamlit interface for interactive analysis.

## Testing

Run tests using:
```bash
pytest tests/
```

## License

MIT