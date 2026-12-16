-- =============================================================================
-- Teste manual da retenção de 90 dias (ADR #13): "conversa com mais de 90 dias
-- é apagada sozinha, com as mensagens; o resto fica".
--
-- Como rodar: cole o arquivo inteiro no SQL Editor do Supabase e clique em Run.
-- O resultado é uma tabela com uma linha por caso: o esperado, o obtido e se bateu (ok).
--
-- Não deixa nada no banco: o teste roda dentro de um bloco BEGIN ... EXCEPTION
-- do PL/pgSQL e termina lançando um erro de propósito. O erro desfaz tudo o que
-- o bloco fez (como um ROLLBACK), inclusive as conversas reais com mais de 90 dias
-- que a função apagaria. Os números sobrevivem porque ficam em variáveis, e
-- variável não é desfeita.
-- Pré-requisito: a migration schedule_conversation_retention aplicada.
-- =============================================================================


-- 1. Preparação ---------------------------------------------------------------

-- Função temporária: existe só nesta sessão e some sozinha quando a conexão fecha.
drop function if exists pg_temp.testar_retencao();
create function pg_temp.testar_retencao()
returns table (caso int, descricao text, esperado text, obtido text, ok boolean)
language plpgsql
as $f$
declare
    v_velha                uuid;
    v_recente              uuid;
    v_apagadas             int;
    v_velha_existe         boolean;
    v_velha_mensagens      bigint;
    v_recente_existe       boolean;
    v_recente_mensagens    bigint;
    v_agendamentos_antes   bigint;
    v_agendamentos_depois  bigint;
begin
    begin
        select count(*) into v_agendamentos_antes from public.appointments;

        -- 2. Os casos ---------------------------------------------------------
        -- Uma conversa de 91 dias (tem que sumir) e uma de 89 (tem que ficar),
        -- cada uma com uma mensagem.
        insert into public.conversations (room_name, started_at)
        values ('TESTE retenção 91 dias', now() - interval '91 days')
        returning id into v_velha;

        insert into public.conversations (room_name, started_at)
        values ('TESTE retenção 89 dias', now() - interval '89 days')
        returning id into v_recente;

        insert into public.messages (conversation_id, role, content)
        values (v_velha,   'user', 'TESTE mensagem da conversa de 91 dias'),
               (v_recente, 'user', 'TESTE mensagem da conversa de 89 dias');

        -- O mesmo comando que o job roda todo dia.
        v_apagadas := public.delete_expired_conversations();

        select exists (select 1 from public.conversations where id = v_velha)   into v_velha_existe;
        select exists (select 1 from public.conversations where id = v_recente) into v_recente_existe;
        select count(*) into v_velha_mensagens   from public.messages where conversation_id = v_velha;
        select count(*) into v_recente_mensagens from public.messages where conversation_id = v_recente;
        select count(*) into v_agendamentos_depois from public.appointments;

        -- Erro de propósito: desfaz tudo o que este bloco fez.
        raise exception 'desfazer o teste' using errcode = 'TR001';
    exception
        when sqlstate 'TR001' then null;   -- só o nosso erro; qualquer outro aparece na tela
    end;

    -- 3. Resultado ------------------------------------------------------------
    return query values
        (1, 'Conversa de 91 dias',
            'apagada',  case when v_velha_existe then 'mantida' else 'apagada' end,
            not v_velha_existe),
        (2, 'Mensagem da conversa de 91 dias (CASCADE)',
            '0',        v_velha_mensagens::text,
            v_velha_mensagens = 0),
        (3, 'Conversa de 89 dias',
            'mantida',  case when v_recente_existe then 'mantida' else 'apagada' end,
            v_recente_existe),
        (4, 'Mensagem da conversa de 89 dias',
            '1',        v_recente_mensagens::text,
            v_recente_mensagens = 1),
        (5, 'Agendamentos (fora da retenção)',
            v_agendamentos_antes::text, v_agendamentos_depois::text,
            v_agendamentos_antes = v_agendamentos_depois),
        (6, 'Retorno da função (conta também conversas reais antigas)',
            '>= 1',     v_apagadas::text,
            v_apagadas >= 1),
        (7, 'anon pode chamar a função pela API?',
            'não',      case when has_function_privilege('anon', 'public.delete_expired_conversations()', 'execute') then 'sim' else 'não' end,
            not has_function_privilege('anon', 'public.delete_expired_conversations()', 'execute')),
        (8, 'authenticated pode chamar a função pela API?',
            'não',      case when has_function_privilege('authenticated', 'public.delete_expired_conversations()', 'execute') then 'sim' else 'não' end,
            not has_function_privilege('authenticated', 'public.delete_expired_conversations()', 'execute')),
        (9, 'Job diário agendado e ativo',
            '0 6 * * *', coalesce((select j.schedule from cron.job j where j.jobname = 'delete-expired-conversations' and j.active), 'ausente'),
            exists (select 1 from cron.job j where j.jobname = 'delete-expired-conversations' and j.active and j.schedule = '0 6 * * *'));
end;
$f$;


-- Último comando = o que o SQL Editor mostra na tela.
select * from pg_temp.testar_retencao() order by caso;
