import asyncio
import csv
import json
import re
from typing import Any

from bs4 import BeautifulSoup
from curl_cffi.requests import AsyncSession
from playwright.async_api import async_playwright

MAX_THREADS = 10
CHART_URL = "https://www.imdb.com/chart/moviemeter/"
BASE_URL = "https://www.imdb.com"
OUTPUT_FILE = "filmes_populares.csv"
WAF_WAIT_SECONDS = 45

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

CSV_FIELDS = [
    "posicao",
    "titulo",
    "ano",
    "nota",
    "votos",
    "generos",
    "duracao",
    "classificacao",
    "diretores",
    "elenco",
    "sinopse",
    "url",
]


def _is_waf_challenge(html: str) -> bool:
    return "awsWafCookieDomainList" in html and len(html) < 5000


def _has_imdb_content(html: str) -> bool:
    if _is_waf_challenge(html):
        return False
    return (
        'type="application/ld+json"' in html
        or "__NEXT_DATA__" in html
        or "ipc-metadata-list-summary-item" in html
    )


def _load_json_ld_blocks(soup: BeautifulSoup) -> list[Any]:
    blocks: list[Any] = []
    for script in soup.find_all("script", type="application/ld+json"):
        raw = script.string or script.get_text()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(data, list):
            blocks.extend(data)
        else:
            blocks.append(data)
    return blocks


def _normalize_genres(genres: Any) -> str:
    if isinstance(genres, list):
        return ", ".join(str(item) for item in genres)
    return str(genres) if genres else ""


def _normalize_people(people: Any) -> str:
    if isinstance(people, dict):
        people = [people]
    if not isinstance(people, list):
        return ""
    return ", ".join(person.get("name", "") for person in people if isinstance(person, dict))


def parse_chart_movies(html: str) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "lxml")
    movies: list[dict[str, Any]] = []

    for block in _load_json_ld_blocks(soup):
        if block.get("@type") != "ItemList":
            continue

        for entry in block.get("itemListElement", []):
            item = entry.get("item", entry)
            rating = item.get("aggregateRating", {})
            movies.append(
                {
                    "posicao": entry.get("position", len(movies) + 1),
                    "titulo": item.get("name", ""),
                    "ano": "",
                    "nota": rating.get("ratingValue", ""),
                    "votos": rating.get("ratingCount", ""),
                    "generos": _normalize_genres(item.get("genre", "")),
                    "duracao": item.get("duration", ""),
                    "classificacao": item.get("contentRating", ""),
                    "diretores": "",
                    "elenco": "",
                    "sinopse": item.get("description", ""),
                    "url": item.get("url", ""),
                }
            )

        if movies:
            return movies

    for rank, element in enumerate(
        soup.select("li.ipc-metadata-list-summary-item"), start=1
    ):
        link = element.find("a", href=re.compile(r"/title/tt\d+"))
        if not link:
            continue

        href = link.get("href", "")
        url = href if href.startswith("http") else f"{BASE_URL}{href.split('?')[0]}"
        title = link.get("aria-label") or link.get_text(strip=True)
        rating_el = element.select_one('[data-testid="ratingGroup--imdb-rating"] span')

        movies.append(
            {
                "posicao": rank,
                "titulo": title,
                "ano": "",
                "nota": rating_el.get_text(strip=True) if rating_el else "",
                "votos": "",
                "generos": "",
                "duracao": "",
                "classificacao": "",
                "diretores": "",
                "elenco": "",
                "sinopse": "",
                "url": url,
            }
        )

    return movies


def parse_movie_details(html: str) -> dict[str, str]:
    soup = BeautifulSoup(html, "lxml")
    details = {
        "ano": "",
        "diretores": "",
        "elenco": "",
        "sinopse": "",
        "generos": "",
        "duracao": "",
        "classificacao": "",
    }

    for block in _load_json_ld_blocks(soup):
        if block.get("@type") not in {"Movie", "TVSeries"}:
            continue

        date_published = block.get("datePublished", "")
        details["ano"] = str(date_published)[:4] if date_published else ""
        details["diretores"] = _normalize_people(block.get("director"))
        actors = block.get("actor", [])
        if isinstance(actors, dict):
            actors = [actors]
        details["elenco"] = _normalize_people(actors[:5] if isinstance(actors, list) else [])
        details["sinopse"] = block.get("description", "") or details["sinopse"]
        details["generos"] = _normalize_genres(block.get("genre", ""))
        details["duracao"] = block.get("duration", "") or details["duracao"]
        details["classificacao"] = block.get("contentRating", "") or details["classificacao"]
        break

    if not details["ano"]:
        year_el = soup.select_one('[data-testid="title-details-releasedate"] a')
        if year_el:
            details["ano"] = year_el.get_text(strip=True)

    return details


async def bootstrap_imdb_session() -> tuple[dict[str, str], str]:
    """
    O IMDB usa AWS WAF. Um navegador real (Playwright) resolve o desafio
    e fornece cookies validos para as requisicoes concorrentes seguintes.
    """
    print("Abrindo navegador para autenticar no IMDB (AWS WAF)...")

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent=HEADERS["User-Agent"],
            locale="en-US",
        )
        page = await context.new_page()
        await page.goto(CHART_URL, wait_until="domcontentloaded", timeout=60000)

        for attempt in range(WAF_WAIT_SECONDS):
            try:
                html = await page.content()
            except Exception:
                await asyncio.sleep(1)
                continue

            if _has_imdb_content(html):
                cookies = {cookie["name"]: cookie["value"] for cookie in await context.cookies()}
                await browser.close()
                print("Autenticacao concluida. Iniciando coleta dos filmes...")
                return cookies, html

            await asyncio.sleep(1)

        await browser.close()

    raise RuntimeError(
        "Nao foi possivel acessar o IMDB apos aguardar o desafio AWS WAF. "
        "Verifique sua conexao e tente novamente."
    )


async def fetch_html(
    session: AsyncSession,
    url: str,
    semaphore: asyncio.Semaphore,
) -> str:
    async with semaphore:
        response = await session.get(url, timeout=30)
        response.raise_for_status()
        html = response.text

    if _is_waf_challenge(html):
        raise RuntimeError(f"IMDB bloqueou a requisicao para {url}")

    return html


async def enrich_movie(
    session: AsyncSession,
    semaphore: asyncio.Semaphore,
    movie: dict[str, Any],
) -> dict[str, Any]:
    if not movie.get("url"):
        return movie

    try:
        html = await fetch_html(session, movie["url"], semaphore)
        details = parse_movie_details(html)

        for field, value in details.items():
            if value and not movie.get(field):
                movie[field] = value
    except Exception as error:
        print(f"Erro ao buscar '{movie.get('titulo', movie['url'])}': {error}")

    return movie


async def scrape_popular_movies() -> list[dict[str, Any]]:
    cookies, chart_html = await bootstrap_imdb_session()
    movies = parse_chart_movies(chart_html)

    if not movies:
        raise RuntimeError("Nenhum filme encontrado na pagina de filmes populares do IMDB.")

    semaphore = asyncio.Semaphore(MAX_THREADS)

    async with AsyncSession(
        impersonate="chrome120",
        headers=HEADERS,
        cookies=cookies,
        max_clients=MAX_THREADS,
    ) as session:
        tasks = [enrich_movie(session, semaphore, movie) for movie in movies]
        return await asyncio.gather(*tasks)


def save_to_csv(movies: list[dict[str, Any]], filepath: str = OUTPUT_FILE) -> None:
    with open(filepath, "w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(movies)


def main() -> None:
    print(f"Iniciando web scraping do IMDB (max_threads={MAX_THREADS})...")
    movies = asyncio.run(scrape_popular_movies())
    save_to_csv(movies)
    print(f"{len(movies)} filmes populares salvos em '{OUTPUT_FILE}'.")


if __name__ == "__main__":
    main()
