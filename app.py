    display_cols = [
        "exchange","symbol","signal","opportunity_status","signal_score",
        "price","volume_24h_usd","funding_rate","rsi","adx","rvol",
        "entry","stop_loss","take_profit","risk_reward"
    ]
    st.markdown("## VEXA — MARKET SCANNER")
    st.dataframe(view[display_cols], use_container_width=True, hide_index=True)

    st.markdown("## OPORTUNIDADES CONFIRMADAS")
    if confirmed.empty:
        st.info("Nenhuma oportunidade confirmada neste ciclo.")
    else:
        st.dataframe(confirmed[[
            "exchange","symbol","signal","signal_score","price",
            "entry","stop_loss","take_profit","atr","risk_reward",
            "rsi","adx","rvol"
        ]], use_container_width=True, hide_index=True)

        st.markdown("### Gráficos das oportunidades deste ciclo")
        for _, opportunity in confirmed.head(5).iterrows():
            chart_title = (
                f'{opportunity["exchange"]} | {opportunity["symbol"]} '
                f'| {opportunity["signal"]}'
            )
            with st.expander(f"📊 {chart_title}", expanded=False):
                try:
                    opportunity_candles = get_chart_candles(
                        opportunity["exchange"],
                        opportunity["symbol"],
                        anchor_ms=int(opportunity["candle_timestamp"]),
                    )
                    render_candlestick_chart(
                        opportunity_candles,
                        chart_title + " | 15M",
                        entry=opportunity["entry"],
                        stop_loss=opportunity["stop_loss"],
                        take_profit=opportunity["take_profit"],
                        signal_timestamp=opportunity["candle_timestamp"],
                    )
                except Exception as chart_error:
                    st.warning(f"Não foi possível carregar este gráfico: {chart_error}")

    st.markdown("## VEXA — OPPORTUNITY HISTORY")
    if not supabase_ready:
        st.info("O histórico será exibido assim que a conexão com o Supabase estiver configurada.")
    else:
        try:
            history_df = load_opportunity_history()
            if history_df.empty:
                st.info("Ainda não existem oportunidades registradas. Os próximos sinais LONG/SHORT serão salvos automaticamente.")
            else:
                history_display = history_df.copy()
                history_display["detected_at"] = (
                    pd.to_datetime(history_display["detected_at"], utc=True)
                    .dt.tz_convert(BR_TZ)
                    .dt.strftime("%d/%m/%Y %H:%M:%S")
                )
                history_display = history_display.rename(columns={
                    "detected_at": "Identificada em (Brasília)",
                    "exchange": "Corretora",
                    "symbol": "Ativo",
                    "direction": "Direção",
                    "timeframe": "Timeframe",
                    "status": "Status",
                    "entry": "Entrada",
                    "stop_loss": "Stop Loss",
                    "take_profit": "Take Profit",
                    "signal_score": "Pontuação",
                    "rsi": "RSI",
                    "adx": "ADX",
                    "rvol": "RVOL",
                })
                st.dataframe(
                    history_display[[
                        "Identificada em (Brasília)", "Corretora", "Ativo", "Direção",
                        "Timeframe", "Status", "Entrada", "Stop Loss",
                        "Take Profit", "Pontuação", "RSI", "ADX", "RVOL"
                    ]],
                    use_container_width=True,
                    hide_index=True,
                )

                st.markdown("### Visualizar gráfico de uma oportunidade histórica")
                history_chart_timeframe = st.segmented_control(
                    "Período do gráfico histórico",
                    options=["5m", "15m", "1h", "4h", "1d"],
                    default="15m",
                    key="vexa_history_chart_timeframe",
                )
                history_options = history_df.to_dict("records")
                history_selected_id = st.selectbox(
                    "Selecione o registro",
                    options=[item["id"] for item in history_options],
                    format_func=lambda value: next(
                        f'{item["exchange"]} | {item["symbol"]} | {item["direction"]} | {format_brasilia(item["detected_at"])} (Brasília)'
                        for item in history_options if item["id"] == value
                    ),
                    key="vexa_history_chart_select",
                )
                selected_history = next(
                    item for item in history_options
                    if item["id"] == history_selected_id
                )
                try:
                    historical_candles = get_chart_candles(
                        selected_history["exchange"],
                        selected_history["symbol"],
                        chart_timeframe=history_chart_timeframe,
                        anchor_ms=int(selected_history["candle_timestamp"]),
                    )
                    render_candlestick_chart(
                        historical_candles,
                        f'{selected_history["exchange"]} | {selected_history["symbol"]} | {selected_history["direction"]} | {history_chart_timeframe.upper()}',
                        entry=selected_history["entry"],
                        stop_loss=selected_history["stop_loss"],
                        take_profit=selected_history["take_profit"],
                        signal_timestamp=selected_history["candle_timestamp"],
                        height=390,
                    )
                except Exception as chart_error:
                    st.warning(f"Gráfico histórico indisponível: {chart_error}")

                pending_history = history_df[history_df["status"] == "NEW"]
                if not pending_history.empty:
                    st.caption("Confirmação manual: selecione uma oportunidade NEW que você validou.")
                    history_options = pending_history.to_dict("records")
                    selected_id = st.selectbox(
                        "Oportunidade para confirmar",
                        options=[item["id"] for item in history_options],
                        format_func=lambda value: next(
                            f'{item["exchange"]} | {item["symbol"]} | {item["direction"]} | {format_brasilia(item["detected_at"])} (Brasília)'
                            for item in history_options if item["id"] == value
                        ),
                        key="vexa_history_confirm_select",
                    )
                    if st.button("✓ Confirmar oportunidade selecionada", key="vexa_confirm_history"):
                        confirm_opportunity(selected_id)
                        st.success("Oportunidade confirmada. O histórico foi atualizado.")
                        st.rerun()
        except Exception as db_error:
            st.warning(f"Não foi possível consultar o histórico Supabase: {db_error}")

    st.markdown("## PRÉ-OPORTUNIDADES")
    pre_df = df[df["opportunity_status"] == "PRÉ-OPORTUNIDADE"]
    if pre_df.empty:
        st.info("Nenhuma pré-oportunidade neste ciclo.")
    else:
        st.dataframe(pre_df[[
            "exchange","symbol","score_long","score_short","signal_score",
            "rsi","adx","rvol"
        ]], use_container_width=True, hide_index=True)

    if errors:
        with st.expander(f"Detalhes das {len(errors)} falhas"):
            st.dataframe(pd.DataFrame(errors), use_container_width=True, hide_index=True)

    st.caption("Entrada é preço de referência do último candle fechado, não preço garantido de execução. TP/SL são níveis teóricos por ATR (1,5x / 3x). Sinais não são recomendação financeira.")
except Exception as exc:
    st.error(f"Falha ao carregar o VEXA: {exc}")
    st.info("Tente atualizar a aplicação. Se o erro persistir, envie a mensagem completa.")
