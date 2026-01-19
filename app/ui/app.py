import streamlit as st
from app.state.store import load_state, save_state

state_id = st.text_input("State ID")
if state_id:
    state = load_state(state_id)
    st.json(state)
    
    if st.button("Approve"):
        state["human_approved"] = True
        save_state(state_id, state)
