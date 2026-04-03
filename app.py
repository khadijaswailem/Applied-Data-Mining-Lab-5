#Task 4 (Bonus)
import streamlit as st
import json
from travel_assistant import answer_travel_question

# Page configuration
st.set_page_config(
    page_title="Grounded Travel Assistant",
    page_icon="✈️",
    layout="centered",
)

st.title("✈️ Grounded Travel Assistant")
st.caption(
    "Powered by a local Qwen model via Ollama + live web retrieval (RAG)."
)


#session state to store chat history
if "history" not in st.session_state:
    st.session_state.history = []   #list of {"query": , "result":}



#Chat input
query = st.chat_input("Ask a travel question…")

if query:
    with st.spinner("Retrieving context and generating answer…"):
        try:
            result = answer_travel_question(query)
            st.session_state.history.append({"query": query, "result": result})
        except Exception as e:
            st.error(f"Error: {e}")



#Display conversation history (newest first)
for turn in reversed(st.session_state.history):
    q = turn["query"]
    r = turn["result"]

    with st.chat_message("user"):
        st.write(q)

    with st.chat_message("assistant"):
        #Summary card
        grounded_badge = "🟢 Grounded" if r.get("grounded") else "🔴 Ungrounded"
        st.markdown(
            f"**{r.get('destination', '—')}** · "
            f"`{r.get('query_type', '—')}` · {grounded_badge}"
        )

        #Answer 
        st.markdown("**Answer**")
        st.write(r.get("answer", "—"))

        #Travel tips 
        tips = r.get("travel_tips", [])
        if tips:
            st.markdown("**Travel Tips**")
            for tip in tips:
                st.write(f"• {tip}")

        #Sources
        sources = r.get("source_titles", [])
        if sources:
            st.markdown("**Sources**")
            for title in sources:
                st.write(f"- {title}")

        #Raw JSON expander 
        with st.expander("View raw JSON response"):
            st.json(r)

#Sidebar: clear history
with st.sidebar:
    st.header("Options")
    if st.button("🗑️ Clear chat history"):
        st.session_state.history = []
        st.rerun()
    st.markdown("---")
    st.markdown(
        "**Model:** `qwen2:0.5b` via Ollama  \n"
        "**Retrieval:** DuckDuckGo (top-3 snippets)  \n"
        "**Output:** Strict JSON schema"
    )
