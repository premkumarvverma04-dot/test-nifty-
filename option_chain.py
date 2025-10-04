# -*- coding: utf-8 -*-
"""
This script fetches and displays option chain data from the Kite Connect API.
"""

import logging
from kiteconnect import KiteConnect
import pandas as pd
import os
from datetime import date, timedelta

# Setup logging
logging.basicConfig(level=logging.INFO)


def get_instruments(kite, exchange="NFO", cache=True):
    """
    Fetches the list of instruments from the Kite Connect API and caches it.
    """
    cache_file = f"{exchange}_instruments.csv"
    if cache and os.path.exists(cache_file):
        logging.info(f"Loading instruments from cache: {cache_file}")
        return pd.read_csv(cache_file)

    logging.info("Fetching instruments from API...")
    instrument_dump = kite.instruments(exchange)
    instrument_df = pd.DataFrame(instrument_dump)

    if cache:
        logging.info(f"Saving instruments to cache: {cache_file}")
        instrument_df.to_csv(cache_file, index=False)

    return instrument_df


def get_option_chain(kite, instrument_df, underlying_symbol, exchange="NFO"):
    """
    Determines the option chain for a given underlying symbol.
    """
    # Find the nearest expiry date
    nifty_options = instrument_df[
        (instrument_df['name'] == underlying_symbol) &
        (instrument_df['segment'] == exchange) &
        (instrument_df['instrument_type'] == 'CE')
    ]
    nearest_expiry = sorted(nifty_options['expiry'].unique())[0]
    logging.info(f"Nearest expiry date: {nearest_expiry}")

    # Get the LTP of the underlying
    underlying_instrument = f"{exchange}:{underlying_symbol}"
    ltp_data = kite.ltp(underlying_instrument)
    ltp = ltp_data[underlying_instrument]['last_price']
    logging.info(f"LTP of {underlying_symbol}: {ltp}")

    # Find the ATM strike
    atm_strike = round(ltp / 50) * 50
    logging.info(f"ATM strike: {atm_strike}")

    # Select 5 strikes above and 5 below ATM
    strike_prices = [atm_strike + i * 50 for i in range(-5, 6)]

    # Filter for the selected strikes and expiry
    option_chain_df = instrument_df[
        (instrument_df['name'] == underlying_symbol) &
        (instrument_df['segment'] == exchange) &
        (instrument_df['expiry'] == nearest_expiry) &
        (instrument_df['strike'].isin(strike_prices))
    ]

    return option_chain_df


def main():
    """
    Main function to fetch and display option chain data.
    """
    # --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- ---
    # --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- ---
    # --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- ---
    # IMPORTANT: Replace with your actual API key and access token
    # --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- ---
    api_key = "YOUR_API_KEY"
    access_token = "YOUR_ACCESS_TOKEN"
    # --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- ---
    # --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- ---
    # --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- ---

    # Initialize KiteConnect client
    try:
        kite = KiteConnect(api_key=api_key)
        kite.set_access_token(access_token)
        logging.info("Successfully initialized KiteConnect client.")
    except Exception as e:
        logging.error(f"Failed to initialize KiteConnect client: {e}")
        return

    # --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- ---
    # Configuration
    # --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- ---
    underlying_symbol = "NIFTY"  # e.g., "NIFTY", "BANKNIFTY"
    exchange = "NFO"
    # --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- ---

    # Fetch instruments
    instrument_df = get_instruments(kite, exchange=exchange)

    # Fetch and display the option chain
    try:
        option_chain_df = get_option_chain(kite, instrument_df, underlying_symbol, exchange)
        if not option_chain_df.empty:
            processed_df = fetch_and_process_data(kite, option_chain_df)
            display_option_chain(processed_df)
            display_summary_statistics(processed_df)
            display_pcr_ratios(processed_df)
        else:
            logging.warning("No options found for the selected criteria.")

    except Exception as e:
        logging.error(f"An error occurred in the main process: {e}")


def fetch_and_process_data(kite, option_chain_df):
    """
    Fetches real-time and historical data for the option chain.
    """
    # Get the list of instrument tokens
    instrument_tokens = option_chain_df['instrument_token'].tolist()

    # Fetch real-time quotes
    quotes = kite.quote(instrument_tokens)
    logging.info("Successfully fetched real-time quotes.")

    # Process quotes
    processed_data = []
    for token in instrument_tokens:
        instrument_data = option_chain_df[option_chain_df['instrument_token'] == token].iloc[0]
        quote = quotes[str(token)]

        # Fetch historical data for previous day's OI
        to_date = date.today()
        from_date = to_date - timedelta(days=5)  # Fetch a few days to be safe
        historical_data = kite.historical_data(token, from_date, to_date, "day", oi=True)

        prev_day_oi = 0
        if historical_data:
            # Find the OI of the last available day that is not today
            for record in reversed(historical_data):
                if record['date'].date() < to_date:
                    prev_day_oi = record['oi']
                    break

        # Calculate changes
        oi_change = quote['oi'] - prev_day_oi
        ltp_change = quote['last_price'] - quote['ohlc']['close']

        processed_data.append({
            'tradingsymbol': instrument_data['tradingsymbol'],
            'strike': instrument_data['strike'],
            'type': instrument_data['instrument_type'],
            'open_interest': quote['oi'],
            'oi_change': oi_change,
            'volume': quote['volume'],
            'ltp': quote['last_price'],
            'ltp_change': ltp_change,
        })

    processed_df = pd.DataFrame(processed_data)
    # Calculate volume / OI change ratio
    if not processed_df.empty:
        processed_df['volume_oi_ratio'] = processed_df['volume'] / processed_df['oi_change'].abs()
        processed_df['volume_oi_ratio'] = processed_df['volume_oi_ratio'].fillna(0)

    return processed_df


def display_option_chain(processed_df):
    """
    Displays the option chain in a structured table.
    """
    calls = processed_df[processed_df['type'] == 'CE'].set_index('strike')
    puts = processed_df[processed_df['type'] == 'PE'].set_index('strike')

    # Rename columns for clarity
    calls = calls.rename(columns={
        'open_interest': 'ce_oi', 'oi_change': 'ce_oi_change', 'volume': 'ce_volume',
        'volume_oi_ratio': 'ce_vol_oi_ratio', 'ltp': 'ce_ltp', 'ltp_change': 'ce_ltp_change'
    })
    puts = puts.rename(columns={
        'open_interest': 'pe_oi', 'oi_change': 'pe_oi_change', 'volume': 'pe_volume',
        'volume_oi_ratio': 'pe_vol_oi_ratio', 'ltp': 'pe_ltp', 'ltp_change': 'pe_ltp_change'
    })

    # Merge call and put data
    option_chain_view = pd.concat([
        calls[['ce_oi', 'ce_oi_change', 'ce_volume', 'ce_vol_oi_ratio', 'ce_ltp', 'ce_ltp_change']],
        puts[['pe_oi', 'pe_oi_change', 'pe_volume', 'pe_vol_oi_ratio', 'pe_ltp', 'pe_ltp_change']]
    ], axis=1)

    # Display the option chain
    print("\n--- Option Chain ---")
    print(option_chain_view.to_string())
    print("--------------------\n")


def display_summary_statistics(processed_df):
    """
    Calculates and displays summary statistics for the option chain.
    """
    calls = processed_df[processed_df['type'] == 'CE']
    puts = processed_df[processed_df['type'] == 'PE']

    summary = {
        'Total OI': [calls['open_interest'].sum(), puts['open_interest'].sum()],
        'Total OI Change': [calls['oi_change'].sum(), puts['oi_change'].sum()],
        'Total Volume': [calls['volume'].sum(), puts['volume'].sum()],
        'Avg Vol/OI Ratio': [calls['volume_oi_ratio'].mean(), puts['volume_oi_ratio'].mean()]
    }
    summary_df = pd.DataFrame(summary, index=['Calls', 'Puts'])

    print("\n--- Summary Statistics ---")
    print(summary_df.to_string())
    print("------------------------\n")


def display_pcr_ratios(processed_df):
    """
    Calculates and displays the put-call ratios based on volume and OI change.
    """
    calls = processed_df[processed_df['type'] == 'CE']
    puts = processed_df[processed_df['type'] == 'PE']

    # Calculate total volume and OI change
    call_volume = calls['volume'].sum()
    call_oi_change = calls['oi_change'].abs().sum()
    put_volume = puts['volume'].sum()
    put_oi_change = puts['oi_change'].abs().sum()

    # Avoid division by zero
    if call_oi_change == 0 or put_oi_change == 0:
        logging.warning("Cannot calculate ratios due to zero OI change.")
        return

    # Calculate the volume/OI change ratios
    call_vol_oi_ratio = call_volume / call_oi_change
    put_vol_oi_ratio = put_volume / put_oi_change

    # Calculate final ratios
    puts_to_calls_ratio = (put_vol_oi_ratio / call_vol_oi_ratio) * 100 if call_vol_oi_ratio != 0 else float('inf')
    calls_to_puts_ratio = (call_vol_oi_ratio / put_vol_oi_ratio) * 100 if put_vol_oi_ratio != 0 else float('inf')

    print("\n--- Volume/OI Ratios ---")
    print(f"(Puts Vol/OI) / (Calls Vol/OI): {puts_to_calls_ratio:.2f}%")
    print(f"(Calls Vol/OI) / (Puts Vol/OI): {calls_to_puts_ratio:.2f}%")
    print("------------------------\n")


if __name__ == "__main__":
    main()