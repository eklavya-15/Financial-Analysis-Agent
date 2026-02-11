# app/utils/normalizer.py
from typing import Dict, Any, List

class QuantDataNormalizer:
    METRIC_ALIASES = {
        "Total Revenue": ["totalrevenue", "total_revenue", "revenue"],
        "Gross Profit": ["grossprofit", "gross_profit"],
        "EBITDA": ["ebitda"],
        "Net Income": ["netincome", "net_income"], 
        "Total Assets": ["totalassets", "total_assets"],
        "Total Liabilities": ["totalliabilities", "total_liabilities"],
        "Cash And Cash Equivalents": ["cashandcashequivalents", "cash_and_cash_equivalents"]
    }

    @staticmethod
    def _clean_key(raw_key: str) -> str | None:
        """
        Normalizes keys like 'TeslaTotalRevenue' -> 'Total Revenue'.
        Returns None if the key doesn't match our allowed list.
        """
        if not isinstance(raw_key, str):
            return None
            
        # 1. Normalize the raw key: remove spaces, underscores, and lowercase it
        # Example: "Rivian Total Revenue" -> "riviantotalrevenue"
        sanitized_key = raw_key.lower().replace(" ", "").replace("_", "").strip()
        
        # 2. Check against our aliases
        for clean_name, aliases in QuantDataNormalizer.METRIC_ALIASES.items():
            for alias in aliases:
                # Suffix check handles the dynamic ticker prefix
                if sanitized_key.endswith(alias):
                    return clean_name
        
        return None

    @staticmethod
    def _clean_number(raw_value: Any) -> float | None:
        """Cleans and converts raw string numbers to float. Handles suffixes like K, M, B, T."""
        try:
            import pandas as pd
        except ImportError as e:
            raise RuntimeError(
                "Install locally with: pip install yfinance pandas"
            ) from e        
        if pd.isna(raw_value) or raw_value == "" or raw_value == "-": return None
        if isinstance(raw_value, (int, float)): return float(raw_value)
        s = str(raw_value).strip().upper().replace('$', '').replace(',', '').replace(' ', '')
        if '(' in s and ')' in s: s = '-' + s.replace('(', '').replace(')', '')
        multiplier = 1.0
        if s.endswith('T'): multiplier, s = 1e12, s[:-1]
        elif s.endswith('B'): multiplier, s = 1e9, s[:-1]
        elif s.endswith('M'): multiplier, s = 1e6, s[:-1]
        elif s.endswith('K'): multiplier, s = 1e3, s[:-1]
        try: return float(s) * multiplier
        except ValueError: return None

    @classmethod
    def normalize_dict(cls, raw_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Main entry point. Takes the dictionary from yfinance (orient='index')
        and returns a clean, filtered dictionary.
        
        Input structure: {'TeslaTotalRevenue': {'2023-12-31': 1000},...}
        Output structure: {'Total Revenue': {'2023-12-31': 1000},...}
        """
        clean_data = {}
        for raw_metric, time_series in raw_data.items():
            clean_name = cls._clean_key(raw_metric)
            if not clean_name: continue
            
            clean_series = {}
            for date_key, raw_val in time_series.items():
                val = cls._clean_number(raw_val)
                if val is not None:
                    clean_series[date_key] = val
            if clean_series:
                clean_data[clean_name] = clean_series
        return clean_data

    @staticmethod
    def summarize_metrics(clean_data: Dict[str, Any]) -> Dict[str, Any]:
        summary = {}

        for metric, time_series in clean_data.items():
            sorted_dates = sorted(time_series.keys(), reverse=True)
            if not sorted_dates:
                continue

            latest_date = sorted_dates[0]
            latest_val = time_series[latest_date]
            
            # Extract year from Timestamp or string
            if hasattr(latest_date, 'year'):
                year = str(latest_date.year)
            else:
                year = str(latest_date).split("-")[0]

            entry = {
                "latest": latest_val,
                "previous": None,
                "change_pct": None,
                "year": year
            }

            if len(sorted_dates) > 1:
                prev_date = sorted_dates[1]
                prev_val = time_series[prev_date]
                entry["previous"] = prev_val

                if prev_val != 0:
                    pct_change = ((latest_val - prev_val) / abs(prev_val)) * 100
                    entry["change_pct"] = round(pct_change, 2)
                else:
                    entry["change_pct"] = 0.0

            summary[metric] = entry

        return summary
