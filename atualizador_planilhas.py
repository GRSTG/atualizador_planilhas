import os
import subprocess
import sys
import pandas as pd


def auto_atualizar_via_git():
    """Verifica se há novidades no repositório Git e reinicia o script se atualizar."""
    print("Verificando atualizações do código no Git...")
    try:
        # 1. Busca atualizações no servidor sem alterar os arquivos locais ainda
        subprocess.run(
            ["git", "fetch"],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        # 2. Compara o commit local (HEAD) com o remoto (@{u})
        local = subprocess.check_output(["git", "rev-parse", "HEAD"]).strip()
        remoto = subprocess.check_output(["git", "rev-parse", "@{u}"]).strip()

        if local != remoto:
            print("Nova versão encontrada! Baixando atualizações...")
            subprocess.run(["git", "pull"], check=True)
            print("Código atualizado! Reiniciando o programa...\n")

            # 3. Reinicia o próprio script Python já com o código novo
            os.execv(sys.executable, ["python"] + sys.argv)
        else:
            print("O código já está na versão mais recente.\n")

    except Exception as e:
        print(
            f"Aviso: Não foi possível verificar o Git (rodando versão local). Erro: {e}\n"
        )


def processar_planilha(arquivo_entrada, arquivo_saida):
    """Faz o cruzamento das séries e atualiza as colunas correspondentes."""
    if not os.path.exists(arquivo_entrada):
        print(f"Arquivo '{arquivo_entrada}' não encontrado na pasta.")
        return

    print(f"Processando '{arquivo_entrada}'...")
    df = (
        pd.read_csv(arquivo_entrada, dtype=str)
        if arquivo_entrada.endswith(".csv")
        else pd.read_excel(arquivo_entrada, dtype=str)
    )

    # Limpa espaços em branco
    df.columns = df.columns.str.strip()
    df["Numero de Serie Atual"] = df["Numero de Serie Atual"].str.strip()
    df["Numero de Serie Atual_N"] = df["Numero de Serie Atual_N"].str.strip()
    df["horario"] = df["horario"].str.strip()

    # Mapeia os dados da tabela da esquerda pelo Número de Série
    base_busca = df.dropna(subset=["Numero de Serie Atual"])
    mapa_horario = base_busca.set_index("Numero de Serie Atual")[
        "horario"
    ].to_dict()
    mapa_referencia = base_busca.set_index("Numero de Serie Atual")[
        "Referencia"
    ].to_dict()
    mapa_linha = {
        serie: f"Linha {idx + 2}"
        for idx, serie in df["Numero de Serie Atual"].dropna().items()
    }

    # Preenche as colunas correspondentes da direita
    df["Horario (Correspondente)"] = (
        df["Numero de Serie Atual_N"]
        .map(mapa_horario)
        .fillna("Não encontrado")
    )
    df["Serie na Coluna E"] = (
        df["Numero de Serie Atual_N"].map(mapa_linha).fillna("")
    )
    df["Referencia (Correspondente)"] = (
        df["Numero de Serie Atual_N"].map(mapa_referencia).fillna("")
    )

    # Salva o resultado
    if arquivo_saida.endswith(".csv"):
        df.to_csv(arquivo_saida, index=False, encoding="utf-8-sig")
    else:
        df.to_excel(arquivo_saida, index=False)

    print(f"Concluído! Planilha salva em: {arquivo_saida}")


if __name__ == "__main__":
    # Passo 1: Atualiza o próprio script se houver commit novo no Git
    auto_atualizar_via_git()

    # Passo 2: Executa a tarefa nas planilhas
    processar_planilha("planilha_bruta.csv", "planilha_atualizada.xlsx")
