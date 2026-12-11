alter table conversations
    alter column cost_cents type numeric(10,4);

comment on column conversations.cost_cents is
    'Custo da conversa em centavos de dólar americano (USD): STT + LLM + TTS, a preço de tabela. A conexão do LiveKit fica de fora. Ver a ADR #17 em docs/SYSTEM_DESIGN.md.';
