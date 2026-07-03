# Web Scraping IMDB — Filmes Populares

Projeto de web scraping em Python que coleta os **100 filmes mais populares** do [IMDB MovieMeter](https://www.imdb.com/chart/moviemeter/) e exporta os dados para um arquivo CSV.

## Tecnologias

| Biblioteca | Uso |
|---|---|
| **Asyncio** | Execução assíncrona com até 10 requisições simultâneas |
| **BeautifulSoup** | Parsing do HTML e extração dos dados |
| **Playwright** | Autenticação no IMDB (contorno do AWS WAF) |
| **curl_cffi** | Requisições HTTP com fingerprint de navegador real |
| **csv** (stdlib) | Gravação dos resultados em CSV |

## Estrutura do projeto

```
python-webscraping/
├── scraper.py              # Script principal
├── requirements.txt        # Dependências
├── filmes_populares.csv    # Saída gerada após execução
└── README.md
```

## Pré-requisitos

- Python 3.10 ou superior
- Conexão com a internet

## Instalação

1. Clone ou acesse o diretório do projeto:

```bash
cd python-webscraping
```

2. Instale as dependências:

```bash
pip install -r requirements.txt
```

3. Instale o navegador Chromium usado pelo Playwright:

```bash
python -m playwright install chromium
```

## Como executar

```bash
python scraper.py
```

Saída esperada:

```
Iniciando web scraping do IMDB (max_threads=10)...
Abrindo navegador para autenticar no IMDB (AWS WAF)...
Autenticacao concluida. Iniciando coleta dos filmes...
100 filmes populares salvos em 'filmes_populares.csv'.
```

O arquivo `filmes_populares.csv` será criado (ou sobrescrito) na raiz do projeto.

## Dados extraídos

Cada linha do CSV contém as seguintes colunas:

| Coluna | Descrição |
|---|---|
| `posicao` | Posição no ranking de popularidade |
| `titulo` | Nome do filme |
| `ano` | Ano de lançamento |
| `nota` | Nota média no IMDB |
| `votos` | Quantidade de votos |
| `generos` | Gêneros separados por vírgula |
| `duracao` | Duração (formato ISO 8601, ex.: `PT1H49M`) |
| `classificacao` | Classificação indicativa (PG, PG-13, R, etc.) |
| `diretores` | Diretor(es) |
| `elenco` | Principais atores (até 5) |
| `sinopse` | Resumo da trama |
| `url` | Link da página do filme no IMDB |

## Como funciona

O IMDB utiliza **AWS WAF** (Web Application Firewall), que bloqueia requisições HTTP simples. O scraper contorna isso em duas etapas:

```
┌─────────────────────────────────────────────────────────┐
│  1. Playwright (headless)                               │
│     Abre o chart do IMDB → resolve o desafio WAF        │
│     → retorna cookies válidos + HTML da listagem        │
└──────────────────────────┬──────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────┐
│  2. BeautifulSoup                                       │
│     Extrai título, nota, votos e URL de cada filme      │
│     a partir do JSON-LD embutido na página              │
└──────────────────────────┬──────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────┐
│  3. curl_cffi + Asyncio (max 10 threads)               │
│     Visita cada página de filme em paralelo              │
│     → enriquece com ano, diretores, elenco e sinopse    │
└──────────────────────────┬──────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────┐
│  4. CSV                                                 │
│     Grava os 100 filmes em filmes_populares.csv          │
└─────────────────────────────────────────────────────────┘
```

## Configuração

Constantes editáveis no topo de `scraper.py`:

| Constante | Padrão | Descrição |
|---|---|---|
| `MAX_THREADS` | `10` | Número máximo de requisições simultâneas |
| `OUTPUT_FILE` | `filmes_populares.csv` | Nome do arquivo de saída |
| `WAF_WAIT_SECONDS` | `45` | Tempo máximo de espera pelo desafio WAF |

## Solução de problemas

### Erro de bloqueio WAF

```
RuntimeError: Nao foi possivel acessar o IMDB apos aguardar o desafio AWS WAF.
```

- Verifique sua conexão com a internet.
- Aguarde alguns minutos e execute novamente.
- Confirme que o Chromium do Playwright está instalado (`python -m playwright install chromium`).

### Playwright não encontrado

```
playwright._impl._errors.Error: Executable doesn't exist
```

Execute:

```bash
python -m playwright install chromium
```

### Execução lenta

A coleta completa leva cerca de **1 a 2 minutos**, pois visita 100 páginas individuais de filmes. Isso é esperado.

## Observações

- Os dados refletem o ranking de popularidade do IMDB no momento da execução e podem mudar a qualquer momento.
- Use este projeto apenas para fins educacionais. Respeite os [termos de uso do IMDB](https://www.imdb.com/conditions).
- Não execute o scraper com alta frequência para evitar bloqueios adicionais.
