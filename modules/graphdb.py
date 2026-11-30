"""HTTP access to the local GraphDB repository"""

import requests

from modules.config import CONFIG

REPOSITORY_URL = CONFIG["graphdb"]["repository_url"]
GRAPH_STORE_URL = f"{REPOSITORY_URL}/rdf-graphs/service"


def run_select(query_text: str) -> str:
    """POST a SELECT query, return the CSV text"""
    response = requests.post(REPOSITORY_URL, data={"query": query_text}, headers={"Accept": "text/csv"})
    response.raise_for_status()
    return response.text


def run_count(query_text: str) -> int:
    """The single number a COUNT query returns"""
    return int(run_select(query_text).strip().splitlines()[1])


def replace_graph(graph_uri: str, turtle_text: str) -> None:
    """PUT Turtle into a named graph, replacing its previous content"""
    response = requests.put(GRAPH_STORE_URL, params={"graph": graph_uri},
                            data=turtle_text.encode("utf-8"),
                            headers={"Content-Type": "text/turtle; charset=utf-8"})
    response.raise_for_status()
