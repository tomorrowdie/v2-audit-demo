"""
V8 Tab 7: Cost Center

Live cost ledger — tracks every API call made through the app.
Reads from the usage_log SQLite table via VaultDatabase.

Metrics displayed:
  - Total cost (USD), total tokens, total API calls
  - Per-model breakdown table
  - 30-day daily burn line chart
  - Raw log (last 200 rows) in a collapsible expander
"""
import streamlit as st

from core.auth.database import VaultDatabase
from config import DEFAULT_CLIENT_ID


def render_cost_center_tab(
    db: VaultDatabase,
    client_id: str = DEFAULT_CLIENT_ID,
) -> None:
    """Render Tab 7: Cost Center."""
    st.subheader("Cost Center")
    st.caption(
        "Estimated API spend across all sessions. "
        "Costs are calculated from token counts × model pricing in config.py."
    )

    # ------------------------------------------------------------------
    # Pull summary data
    # ------------------------------------------------------------------
    summary = db.get_usage_summary(client_id=client_id)
    daily   = db.get_daily_burn(client_id=client_id, days=30)

    total_cost   = sum(r["total_cost"]   for r in summary)
    total_tokens = sum(
        (r["total_input_tokens"] or 0) + (r["total_output_tokens"] or 0)
        for r in summary
    )
    total_calls  = sum(r["total_calls"]  for r in summary)

    # ------------------------------------------------------------------
    # Top-level metric cards
    # ------------------------------------------------------------------
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("💰 Total Cost (USD)", f"${total_cost:.4f}")
    with col2:
        st.metric("🔢 Total Tokens", f"{total_tokens:,}")
    with col3:
        st.metric("📡 Total API Calls", f"{total_calls:,}")

    st.markdown("---")

    if not summary:
        st.info(
            "No API calls recorded yet. "
            "Run audits or page chats to see cost data here."
        )
        return

    # ------------------------------------------------------------------
    # Per-model breakdown
    # ------------------------------------------------------------------
    st.markdown("#### By Model")
    rows = []
    for r in summary:
        rows.append({
            "Provider":       r["model_provider"],
            "Model":          r["model_name"],
            "Calls":          r["total_calls"],
            "Input Tokens":   r.get("total_input_tokens") or 0,
            "Output Tokens":  r.get("total_output_tokens") or 0,
            "Cost (USD)":     f"${r['total_cost']:.4f}",
        })
    st.dataframe(rows, use_container_width=True, hide_index=True)

    # ------------------------------------------------------------------
    # Daily burn chart (30 days)
    # ------------------------------------------------------------------
    if daily:
        st.markdown("#### Daily Burn — last 30 days")
        try:
            import pandas as pd
            df_daily = pd.DataFrame(daily)
            df_daily["day"]  = pd.to_datetime(df_daily["day"])
            df_daily["cost"] = df_daily["cost"].astype(float)
            df_daily = df_daily.sort_values("day")
            st.line_chart(
                df_daily.set_index("day")[["cost"]],
                y_label="USD",
            )
        except Exception as exc:
            st.warning(f"Chart unavailable: {exc}")

    # ------------------------------------------------------------------
    # Raw usage log (last 200 rows)
    # ------------------------------------------------------------------
    st.markdown("---")
    with st.expander("🗂️ Raw Usage Log (last 200 rows)"):
        try:
            with db._connect() as conn:
                raw_rows = conn.execute(
                    """
                    SELECT timestamp, operation, model_provider, model_name,
                           input_tokens, output_tokens,
                           ROUND(estimated_cost, 6) AS cost_usd,
                           document_id, session_id
                    FROM usage_log
                    WHERE client_id = ?
                    ORDER BY timestamp DESC
                    LIMIT 200
                    """,
                    (client_id,),
                ).fetchall()
        except Exception as exc:
            st.error(f"Could not query usage_log: {exc}")
            return

        if raw_rows:
            import pandas as pd
            df_raw = pd.DataFrame([dict(r) for r in raw_rows])
            st.dataframe(df_raw, use_container_width=True, hide_index=True)
        else:
            st.caption("No records yet.")
