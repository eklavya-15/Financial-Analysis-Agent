import streamlit as st
from app.state.store import load_state, save_state
import logging

logger = logging.getLogger(__name__)
logger.info("UI app initialized")

state_id = st.text_input("State ID")
if state_id:
    logger.info(f"State ID entered: {state_id}")
    state = load_state(state_id)
    logger.info("State loaded successfully")
    st.json(state)

    if st.button("Approve"):
        logger.info("Approve button clicked")
        state["human_approved"] = True
        save_state(state_id, state)
        logger.info("State updated with approval")
