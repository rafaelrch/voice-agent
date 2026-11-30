# Teste de sanidade: não testa regra de negócio nenhuma.
# Ele só prova que o ambiente está montado do jeito certo:
#   1. o pytest encontra arquivos que começam com "test_";
#   2. o pacote voice_agent (em src/) está instalado no .venv e pode ser importado.
# Se este import falhar, o problema é de estrutura (layout src, build-system), não de código.
from voice_agent import main


# O pytest roda toda função cujo nome começa com "test_".
def test_pacote_importa_e_main_existe():
    # callable() devolve True para qualquer coisa que pode ser chamada com (),
    # como funções. Aqui confirma que o "main" do [project.scripts] existe.
    assert callable(main)
