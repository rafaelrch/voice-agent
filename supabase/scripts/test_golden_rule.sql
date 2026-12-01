-- =============================================================================
-- Teste manual da regra de ouro: "nunca dois agendamentos no mesmo horário".
--
-- Como rodar: cole o arquivo inteiro no SQL Editor do Supabase e clique em Run.
-- O resultado é uma tabela com uma linha por caso: o esperado, o obtido e se bateu (ok).
--
-- Não é migration (não muda a estrutura) nem seed (não deixa dados):
-- os agendamentos de teste usam um dia distante (2099) e são apagados no fim.
-- Pré-requisito: as duas migrations e o seed aplicados (precisa do serviço "consulta").
-- =============================================================================


-- 1. Preparação ---------------------------------------------------------------

-- Tabela temporária para guardar o resultado de cada caso.
-- "temp" = existe só nesta sessão e some sozinha quando a conexão fecha.
drop table if exists pg_temp.resultado_teste;
create temp table resultado_teste (
    caso       int,
    descricao  text,
    esperado   text,
    obtido     text,
    ok         boolean,
    mensagem   text
);

-- Função auxiliar (também temporária): executa um comando SQL e anota o que aconteceu.
-- Se o banco recusar o comando, em vez de o script parar no primeiro erro,
-- o bloco "exception" captura o erro e registra qual regra disparou.
drop function if exists pg_temp.tentar(int, text, text, text);
create function pg_temp.tentar(p_caso int, p_descricao text, p_esperado text, p_sql text)
returns void
language plpgsql
as $f$
declare
    v_obtido text;
    v_msg    text;
    v_linhas int;
begin
    begin
        execute p_sql;
        get diagnostics v_linhas = row_count;   -- quantas linhas o comando afetou
        v_obtido := case when v_linhas > 0 then 'aceito' else 'nenhuma linha afetada' end;
    exception
        -- 23P01: a exclusion constraint appointments_no_overlap disparou
        when exclusion_violation then
            v_obtido := 'recusado (sobreposição)';
            v_msg    := sqlstate || ': ' || sqlerrm;
        -- 23514: algum CHECK disparou (ex.: ends_at > starts_at)
        when check_violation then
            v_obtido := 'recusado (check)';
            v_msg    := sqlstate || ': ' || sqlerrm;
        -- qualquer outro erro: aparece na coluna mensagem para investigar
        when others then
            v_obtido := 'erro inesperado';
            v_msg    := sqlstate || ': ' || sqlerrm;
    end;

    insert into pg_temp.resultado_teste
    values (p_caso, p_descricao, p_esperado, v_obtido, v_obtido = p_esperado, v_msg);
end;
$f$;

-- Garante que não sobrou lixo de uma execução anterior.
delete from appointments where patient_name like 'TESTE %';


-- 2. Os casos -----------------------------------------------------------------
-- Cada caso é um comando SQL comum, escrito entre $q$ ... $q$ (um jeito de
-- escrever texto em SQL sem precisar escapar as aspas simples de dentro).
-- Horários com "-03" = horário de Brasília.

select pg_temp.tentar(1,
    'Ana 10:00–10:30 (agenda vazia)',
    'aceito',
    $q$ insert into appointments (patient_name, patient_phone, service_id, starts_at, ends_at)
        values ('TESTE Ana', '11999990001',
                (select id from services where name = 'consulta'),
                '2099-01-05 10:00-03', '2099-01-05 10:30-03') $q$);

select pg_temp.tentar(2,
    'Bruno 10:15–10:45 (cruza com a Ana)',
    'recusado (sobreposição)',
    $q$ insert into appointments (patient_name, patient_phone, service_id, starts_at, ends_at)
        values ('TESTE Bruno', '11999990002',
                (select id from services where name = 'consulta'),
                '2099-01-05 10:15-03', '2099-01-05 10:45-03') $q$);

select pg_temp.tentar(3,
    'Eva 10:30–11:00 (encosta na Ana: o [) permite)',
    'aceito',
    $q$ insert into appointments (patient_name, patient_phone, service_id, starts_at, ends_at)
        values ('TESTE Eva', '11999990003',
                (select id from services where name = 'consulta'),
                '2099-01-05 10:30-03', '2099-01-05 11:00-03') $q$);

select pg_temp.tentar(4,
    'Ana cancela (update do status)',
    'aceito',
    $q$ update appointments
        set status = 'canceled'
        where patient_name = 'TESTE Ana' $q$);

select pg_temp.tentar(5,
    'Bruno 10:00–10:30 (horário da Ana, agora cancelada)',
    'aceito',
    $q$ insert into appointments (patient_name, patient_phone, service_id, starts_at, ends_at)
        values ('TESTE Bruno', '11999990002',
                (select id from services where name = 'consulta'),
                '2099-01-05 10:00-03', '2099-01-05 10:30-03') $q$);

select pg_temp.tentar(6,
    'Davi termina antes de começar (10:45–10:30)',
    'recusado (check)',
    $q$ insert into appointments (patient_name, patient_phone, service_id, starts_at, ends_at)
        values ('TESTE Davi', '11999990004',
                (select id from services where name = 'consulta'),
                '2099-01-05 10:45-03', '2099-01-05 10:30-03') $q$);

-- Bônus: a regra também vale para UPDATE, não só para INSERT.
-- Reativar a Ana agora cruzaria com o Bruno, que pegou o horário dela.
select pg_temp.tentar(7,
    'Ana tenta reativar (o Bruno já pegou o horário)',
    'recusado (sobreposição)',
    $q$ update appointments
        set status = 'booked'
        where patient_name = 'TESTE Ana' $q$);


-- 3. Limpeza e resultado ------------------------------------------------------

delete from appointments where patient_name like 'TESTE %';

-- Último comando = o que o SQL Editor mostra na tela.
select caso, descricao, esperado, obtido, ok, mensagem
from pg_temp.resultado_teste
order by caso;
