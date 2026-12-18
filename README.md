# Carteira de Investimentos

App para acompanhar investimentos do Brasil e do exterior, somados em reais e em dólar e atualizados
sozinhos. Importa os extratos da corretora **Avenue** (PDF e CSV) e o relatório de Imposto de Renda,
então não é preciso digitar compra por compra.

Roda no próprio computador. **Seus dados não saem dele**: ficam na pasta `dados`, ao lado do app.
Não há mensalidade nem cadastro.

## Baixar e abrir (Windows)

1. Baixe **[Carteira-Windows.zip](https://github.com/andrade1996/carteira-investimentos/releases/latest/download/Carteira-Windows.zip)**.
2. Clique com o botão direito no arquivo baixado → **Extrair tudo**.
3. Abra a pasta `Carteira` e dê dois cliques em **`Carteira.exe`**.

O app abre no navegador. Uma janela preta fica aberta junto: ela é o app funcionando; para fechar o app,
feche essa janela.

Na primeira vez o Windows pode mostrar **"O Windows protegeu o computador"**, porque o app não tem
assinatura digital paga. Clique em **Mais informações → Executar assim mesmo**.

## Primeiros passos: importar os extratos da Avenue

Na tela **Importar extrato**, envie os arquivos (pode mandar vários de uma vez):

| Arquivo | O que traz |
|---|---|
| Relatório auxiliar de IR (PDF) | Posição e custo em dólar em 31/12 |
| Relatório de movimentações (CSV) | Compras e vendas do período |
| Extrato mensal (PDF, *Statement*) | Compras e vendas do mês, posição e cota dos fundos |

Todos ficam na área de documentos/extratos do app ou do site da Avenue.

**Na primeira vez:** o relatório de IR do último ano e as movimentações de lá para cá.
**Todo mês:** só o extrato do mês.

Antes de gravar, o app mostra uma prévia com uma **conferência**: a quantidade de cada ativo calculada
a partir dos lançamentos, comparada com a posição do extrato. Arquivos repetidos não duplicam nada.

## As telas

| Tela | Para que serve |
|---|---|
| **Resumo** | Patrimônio em R$ e US$, posições, divisão da carteira e evolução mês a mês |
| **Ativos** | Cadastro de cada investimento (também para o que não é da Avenue: ações, FIIs, CDB, Tesouro) |
| **Movimentações** | Compras, vendas, aplicações e resgates |
| **Cotas dos fundos** | Valor da cota de fundos que não têm cotação na bolsa |
| **Importar extrato** | Leitura automática dos arquivos da Avenue |

### Como o app calcula o valor atual

| Cálculo | Para | De onde vem o valor |
|---|---|---|
| `mercado` | Ações, FIIs e ETFs | Cotação do Yahoo Finance (no Brasil, ticker com `.SA`, ex.: `PETR4.SA`) |
| `manual` | Fundos | Última cota lançada (o extrato da Avenue já traz) |
| `cdi` | CDB, LCI, LCA pós | % do CDI na coluna Taxa (ex.: `110`) |
| `selic` | Tesouro Selic | Taxa Selic diária |
| `pre` | Prefixados | Taxa ao ano na coluna Taxa (ex.: `12.5`) |
| `ipca` | IPCA+ | Taxa acima do IPCA na coluna Taxa (ex.: `6.2`) |

Investimentos em dólar são convertidos pela PTAX do Banco Central. O custo em reais usa a PTAX do dia
de cada compra, então o resultado em R$ inclui a variação do dólar.

**Limitações:** valores de renda fixa são brutos (antes de IR e IOF). Dividendos não entram no cálculo;
o app mostra a valorização das cotas.

## Cuidados

- Faça cópia de segurança da pasta `dados` de vez em quando (pendrive ou nuvem). Antes de cada
  importação o app guarda uma cópia automática em `dados/backup`.
- Para atualizar o app: baixe o zip novo, descompacte e copie a pasta `dados` da versão antiga
  para dentro da pasta nova.

## Para quem vai mexer no código

```bash
pip install -r requirements.txt
streamlit run app.py          # ou: python launcher.py
python -m pytest              # testes (só com dados fictícios)
```

No Windows sem o executável, `iniciar.bat` cria o ambiente Python e abre o app.
Cada envio para a branch `main` roda os testes e gera um novo `Carteira-Windows.zip` em
[Releases](https://github.com/andrade1996/carteira-investimentos/releases) (GitHub Actions).

Estrutura:

- `app.py`: telas (Streamlit)
- `carteira/dados.py`: leitura e gravação dos CSV da pasta `dados`
- `carteira/mercado.py`: cotações (Yahoo Finance) e Banco Central (PTAX, CDI, Selic, IPCA), com cópia local para uso sem internet
- `carteira/calculo.py`: preço médio, valor atual, renda fixa e evolução
- `carteira/importar_avenue.py`: leitura dos arquivos da Avenue e conciliação
- `launcher.py`: ponto de entrada do `Carteira.exe`

**Nunca envie extratos ou a pasta `dados` para este repositório: ele é público.** O `.gitignore` já
bloqueia PDFs, planilhas e a pasta `dados`.
