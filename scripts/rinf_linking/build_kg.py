"""KG materialization: the ERAIL backbone and the text-derived entity layer, validated against the shapes, then loaded into GraphDB"""

import json
import re

import pyshacl
import rdflib
from rdflib.namespace import RDF, XSD

from modules.config import PROCESSED, ROOT
from modules.graphdb import replace_graph, run_count

SHAPES = rdflib.Graph().parse(ROOT / "scripts" / "rinf_linking" / "shapes" / "kg_shapes.ttl")
RAILKG = rdflib.Namespace("https://w3id.org/railkg/")
GRAPHS = {"erail": RAILKG["graph/accidents/erail"], "entities": RAILKG["graph/accidents/entities"]}   # the thesis graphs
ERA = rdflib.Namespace("http://data.europa.eu/949/")
ERA_OP_TYPES = rdflib.Namespace("http://data.europa.eu/949/concepts/op-types/")   # the canonical code-list family
NON_WORD = re.compile(r"[^\w]")


def render_entity_graph() -> rdflib.Graph:
    """links.jsonl as one ReportedEntity per ERA-mappable entity, with one link node per accepted register entry"""
    by_entity = {}
    for line in (PROCESSED / "links.jsonl").read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        if record["entity"]["era_class"]:
            by_entity.setdefault((record["doc_id"], record["entity"]["era_class"], record["entity"]["normalized"]), []).append(record)

    graph = rdflib.Graph()
    graph.bind("railkg", RAILKG)
    unlinked = 0
    for (doc_id, era_class, normalized), records in by_entity.items():
        key = f"{era_class}/{uri_key(normalized)}"
        entity_uri = RAILKG[f"entity/{doc_id}/{key}"]
        add_entity(graph, entity_uri, records[0])
        accepted = [record for record in records if record["decision"] == "link"]
        for record in accepted:
            entry_id = record["chosen"]["canonical_uri"].rsplit("/", 1)[1]
            add_link(graph, RAILKG[f"link/{doc_id}/{key}/{entry_id}"], entity_uri, record)
        if not accepted:
            unlinked += 1
            graph.add((entity_uri, RAILKG.nilReason, rdflib.Literal(records[0]["nil_reason"])))

    links = len(list(graph.subjects(RDF.type, RAILKG.InfrastructureLink)))
    print(f"{len(by_entity)} reported entities, {links} links, {unlinked} nil")
    return graph


def uri_key(normalized: str | float) -> str:
    """The URI-safe form of a normalized matching key"""
    return NON_WORD.sub("-", str(normalized))


def add_entity(graph: rdflib.Graph, entity_uri: rdflib.URIRef, record: dict) -> None:
    """The ReportedEntity node: its accident event, ERA projection, role in the document and evidence"""
    entity = record["entity"]
    mention = entity["mentions"][0]
    graph.add((entity_uri, RDF.type, RAILKG.ReportedEntity))
    graph.add((entity_uri, RAILKG.occurrence, RAILKG[f"occurrence/{record['doc_id']}"]))
    graph.add((entity_uri, RAILKG.name, rdflib.Literal(entity["name"])))
    graph.add((entity_uri, RAILKG.category, rdflib.Literal(entity["category"])))
    graph.add((entity_uri, RAILKG.eraClass, ERA[entity["era_class"]]))
    if entity["era_op_type"]:
        graph.add((entity_uri, RAILKG.eraOpType, ERA_OP_TYPES[entity["era_op_type"]]))

    graph.add((entity_uri, RAILKG.relation, rdflib.Literal(entity["relation"])))
    if entity["relation_detail"]:
        graph.add((entity_uri, RAILKG.relationDetail, rdflib.Literal(entity["relation_detail"])))
    for endpoint in entity["endpoint_keys"]:
        graph.add((entity_uri, RAILKG.sectionEndpoint, RAILKG[f"entity/{record['doc_id']}/OperationalPoint/{uri_key(endpoint)}"]))

    if mention["heading"]:
        graph.add((entity_uri, RAILKG.heading, rdflib.Literal(mention["heading"])))
    graph.add((entity_uri, RAILKG.page, rdflib.Literal(mention["page"])))
    graph.add((entity_uri, RAILKG.evidenceText, rdflib.Literal(mention["evidence"])))
    # a float value is ill-typed for xsd:decimal in rdflib
    graph.add((entity_uri, RAILKG.confidence, rdflib.Literal(str(entity["confidence"]), datatype=XSD.decimal)))


def add_link(graph: rdflib.Graph, link_uri: rdflib.URIRef, entity_uri: rdflib.URIRef, record: dict) -> None:
    """The InfrastructureLink node: the match between one entity and one register entry"""
    chosen = record["chosen"]
    graph.add((link_uri, RDF.type, RAILKG.InfrastructureLink))
    graph.add((link_uri, RAILKG.entity, entity_uri))
    graph.add((link_uri, RAILKG.registerEntry, rdflib.URIRef(chosen["canonical_uri"])))
    graph.add((link_uri, RAILKG.confidence, rdflib.Literal(str(record["confidence"]), datatype=XSD.decimal)))

    if record["entity"]["era_class"] == "KilometricPost":
        graph.add((link_uri, RAILKG.kmOffset, rdflib.Literal(str(record["delta_km"]), datatype=XSD.decimal)))


def validate_against_shapes(graph: rdflib.Graph, name: str) -> None:
    """pyshacl against kg_shapes.ttl; raises on any violation"""
    conforms, _, report = pyshacl.validate(graph, shacl_graph=SHAPES)
    if not conforms:
        raise RuntimeError(f"{name} graph violates kg_shapes.ttl:\n{report}")
    print(f"{name}: {len(graph)} triples, shapes valid")


def main() -> None:
    backbone_turtle = (PROCESSED / "accidents.ttl").read_text(encoding="utf-8")
    backbone = rdflib.Graph().parse(data=backbone_turtle)
    entities = render_entity_graph()
    validate_against_shapes(backbone, "erail")
    validate_against_shapes(entities, "entities")

    replace_graph(GRAPHS["erail"], backbone_turtle)
    replace_graph(GRAPHS["entities"], entities.serialize())
    for name, graph_uri in GRAPHS.items():
        count = run_count(f"SELECT (COUNT(*) AS ?n) WHERE {{ GRAPH <{graph_uri}> {{ ?s ?p ?o }} }}")
        print(f"{name}: {count} triples in the store")


if __name__ == "__main__":
    main()
