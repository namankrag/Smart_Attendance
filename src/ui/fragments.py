"""``@st.fragment``-wrapped UI pieces: they rerun without the whole page."""

import streamlit as st


@st.fragment
def records_table_fragment(df, *, key: str = "records_table") -> None:
    """Render a dataframe inside a fragment so table interactions
    (sorting, scrolling) rerun only the fragment, not the whole page."""
    st.dataframe(df, width="stretch", key=key)
