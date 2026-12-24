# Recepcionista de clínica por voz

Uma recepcionista de IA que conversa por voz, no navegador. O paciente fala, e ela consulta
os horários, marca, remarca ou cancela a consulta e confirma tudo em voz alta.

É um projeto de estudo de engenharia de software e de IA, com uma clínica fictícia.
Está no ar em [agente-voz-ten.vercel.app](https://agente-voz-ten.vercel.app). Depois de um
tempo sem uso, a primeira ligação pode levar até 20 segundos para começar.

## O que ela faz

- Consulta horários livres, agenda, lista, remarca e cancela consultas.
- Para de falar quando o paciente interrompe, mas não por causa de um "aham".
- Pede confirmação antes de mudar a agenda.
- Não dá orientação médica. Numa emergência, manda ligar para o SAMU (192).
- Tem um painel (`/admin`) com a agenda, as conversas, a latência e o custo.

## Como funciona

```mermaid
flowchart LR
    N["Navegador<br>Next.js"] -->|pede um token| A["API<br>FastAPI"]
    N <-->|áudio| L["LiveKit"]
    L <-->|áudio| W["Worker<br>LiveKit Agents"]
    W --> S["Deepgram<br>fala em texto"]
    W --> O["OpenAI<br>decide e responde"]
    W --> F["Fish Audio<br>texto em fala"]
    W --> B[("Postgres<br>Supabase")]
    A --> B
```

O modelo nunca mexe na agenda diretamente. Ele pede uma ferramenta, como `agendar`, e o código
valida e executa. Uma restrição no banco impede duas consultas no mesmo horário, mesmo que o
modelo ou o código erre.

| Peça | Tecnologia | Onde roda |
|---|---|---|
| Site | Next.js, React, Tailwind | Vercel |
| API | Python, FastAPI | Railway |
| Agente de voz | Python, LiveKit Agents | LiveKit Cloud |
| Fala em texto | Deepgram Nova-3 | API externa |
| Modelo | OpenAI | API externa |
| Texto em fala | Fish Audio, com a voz da OpenAI de reserva | API externa |
| Banco | Postgres | Supabase |

## Como o comportamento é testado

Há dois tipos de teste:

- **Testes comuns:** 245, sem chamar IA. Rodam no CI a cada push.
- **Evals:** 17 conversas com o modelo de verdade e uma agenda falsa. O código confere o que ela
  fez, e outra LLM confere o que ela disse. Rodam à mão quando o prompt, uma ferramenta ou o
  modelo muda.

Um exemplo do que os evals mostraram: ela dizia que não havia horário no domingo, quando a clínica
nem abre. A primeira correção resolveu isso e piorou outra conversa. Mudar a mesma linha de lugar
no prompt resolveu as duas.

| Eval | Antes da correção | Linha no fim do prompt | Prompt atual |
|---|---|---|---|
| Domingo fechado | 0/5 | 5/5 | 10/10 |
| Fala confusa | 29/30 | 18/30 | 36/40 |

Todos os casos e resultados estão em [backend/evals](backend/evals/README.md).

## Números

| O quê | Valor |
|---|---|
| Tempo até ela responder, antes dos ajustes (mediana) | 2,9 s |
| Tempo até ela responder, na ligação de agendamento de 24/12/2026 (mediana) | 1,7 s |
| Custo dessa ligação, de 146 s | 1,3 centavo de dólar |

São medições de ligações isoladas, não uma média de uso. Entre as duas, mudaram o esforço de
raciocínio do modelo e o serviço de voz. O custo soma transcrição, modelo e voz a preço de tabela,
sem o LiveKit. A voz usada é um modelo gratuito.

## Rodar na sua máquina

Você precisa de [uv](https://docs.astral.sh/uv/), Node.js, Docker, a CLI do Supabase e contas no
LiveKit Cloud, Deepgram, OpenAI, Fish Audio e Supabase.

**1. Banco.** Na raiz do repositório, conecte o seu projeto do Supabase e aplique as migrações:

```bash
supabase link
supabase db push --include-seed
```

**2. API e agente de voz.** Copie o arquivo de exemplo e preencha as chaves:

```bash
cd backend
cp .env.example .env
docker compose up --build
```

Em `OPENAI_MODEL`, o projeto usa `gpt-6-luna`. O painel só abre com uma `ADMIN_API_KEY` definida.

Use um projeto do LiveKit só seu para desenvolver. O agente local se registra no projeto do `.env`
e pode atender ligações de verdade.

**3. Site.** Em outro terminal, a partir da raiz:

```bash
cd frontend
cp .env.example .env.local
npm ci
npm run dev
```

Abra http://localhost:3000.

**Testes.** Dentro de `backend`:

```bash
uv run pytest -q                                              # testes comuns
EVAL_SAMPLES=5 uv run --env-file .env pytest evals -q         # evals, usam a chave da OpenAI
```

## Onde está cada coisa

| Caminho | O que tem |
|---|---|
| [backend/src/voice_agent](backend/src/voice_agent) | Regras da agenda, ferramentas, API e agente de voz |
| [backend/evals](backend/evals/README.md) | As conversas de teste e os resultados |
| [frontend](frontend) | A página da ligação e o painel |
| [supabase](supabase) | Migrações e dados iniciais |
| [experiments](experiments) | Medições feitas antes de escolher cada serviço |
| [docs/SYSTEM_DESIGN.md](docs/SYSTEM_DESIGN.md) | Arquitetura e as 29 decisões, com o motivo de cada uma |
| [docs/ROADMAP.md](docs/ROADMAP.md) | O passo a passo do projeto, fase por fase |

## Limites conhecidos

- **Identidade:** o telefone é a única identificação. Quem souber o número de um paciente consegue
  mexer na consulta dele. Por isso, não serve para uma clínica real como está.
- **Feriados:** ela só conhece os dias da semana, então oferece horário no Natal.
- **Um profissional:** a agenda ainda não separa médicos.
- **Só navegador:** ela ainda não atende por telefone.

Os próximos passos são responder dúvidas da clínica com RAG, lembrar de quem já ligou e atender
por telefone.

## Privacidade

A recepcionista avisa no início que a conversa é registrada. As transcrições são apagadas depois
de 90 dias. Como é uma demonstração, não use dados reais.

## Crédito

Baseado no "Projeto 02" do [guia do Lucas Albuquerque](https://lucasalbuquerque.me/primeiro-emprego-dev).
