"""The extraction-output schema and the ERA-grounded category vocabulary"""

from typing import Literal, NamedTuple

from pydantic import BaseModel


class Category(NamedTuple):
    """A category of the extraction vocabulary with the ERA concept it projects to"""
    era_class: str | None       # no ERA concept when None
    era_op_type: str | None     # operational-point type code
    definition: str


CATEGORIES = {
    "station": Category("OperationalPoint", "10", "large or major railway node with several functions, basic for the national railway system"),
    "small station": Category("OperationalPoint", "20", "multifunctional operational point, not as big and important as a station"),
    "passenger terminal": Category("OperationalPoint", "30", "station with a dominating passenger-service function, a central hub with large-scale passenger facilities"),
    "freight terminal": Category("OperationalPoint", "40", "station dominantly serving the loading and unloading of freight trains"),
    "depot or workshop": Category("OperationalPoint", "50", "group of tracks used by a depot or workshop for rolling stock maintenance"),
    "train technical services": Category("OperationalPoint", "60", "group of tracks for servicing trains (parking, washing, etc.)"),
    "passenger stop": Category("OperationalPoint", "70", "halt: small operational point with at least one platform, serving local passenger services, without routing or dispatching facilities"),
    "junction": Category("OperationalPoint", "80", "consists of at least one turnout, used mostly for changing the direction of trains, with reduced or no other functions"),
    "border point": Category("OperationalPoint", "90", "located exactly where a border between Member States meets a railway line"),
    "shunting yard": Category("OperationalPoint", "100", "group of tracks used for shunting trains, mostly related to freight traffic"),
    "technical change": Category("OperationalPoint", "110", "point of change of the control-command system, contact line type or track gauge"),
    "private siding": Category("OperationalPoint", "130", "operational point describing a private siding and the way it is linked to the main network"),
    "domestic border point": Category("OperationalPoint", "140", "designated location on the main lines where infrastructure responsibility transitions between infrastructure managers"),
    "tunnel": Category("Tunnel", None, "an excavation or construction around the track allowing the railway to pass higher land, buildings or water"),
    "level crossing": Category("LevelCrossing", None, "an intersection where a railway line crosses a road or a path at the same level"),
    "switch": Category("Switch", None, "a unit of track with movable rails directing vehicles from one track to another, identified by a local number"),
    "signal": Category("Signal", None, "a visual display device beside the track or in the cab conveying the authority to proceed or its advance warning"),
    "track": Category("RunningTrack", None, "a track used for train service movements, named or numbered within an operational point or along a line"),
    "bridge": Category("Bridge", None, "a structure carrying the railway across an obstruction"),
    "overhead line": Category("ContactLineSystem", None, "the contact line system transmitting electrical energy to rail vehicles, including its masts and poles"),
    "block section": Category(None, None, "the portion of a line between two consecutive block signals, occupied by at most one train at a time"),
    "road": Category(None, None, "a road, street or path named as such, including one carried over or under the railway"),
    "other element": Category(None, None, "a physical infrastructure element of none of the kinds above: a platform, a siding, a buffer stop"),
    "settlement": Category(None, None, "a town, village, municipality or region named as such, not a specific rail facility"),
    "line": Category("LinearPositioningSystem", None, "a railway line named by its designation or number, not a place on it"),
    "kilometre post": Category("KilometricPost", None, "a kilometre position on a line given as a number, with no named element at it"),
}

RELATIONS = ["site", "section_endpoint", "route_point"]


# the response models' docstrings travel to the model inside the schema and into the cache key
class ReportedEntity(BaseModel):
    """What the model emits per place, element, line or kilometre position"""
    name: str                       # fullest bare name the report prints
    surfaces: list[str]             # every distinct printed form, verbatim
    category: Literal[*CATEGORIES]
    relation: Literal[*RELATIONS]
    relation_detail: str | None     # a few words of role
    confidence: float


class EntityExtraction(BaseModel):
    """Response schema of one call over a document's evidence"""
    entities: list[ReportedEntity]


class Mention(BaseModel):
    """One located surface with its document-side provenance"""
    surface: str
    char_start: int         # offsets into the evidence text
    char_end: int
    heading: str            # heading path of the owning section
    page: int
    evidence: str           # text around the span


class LocatedEntity(ReportedEntity):
    """An entity with its mentions in evidence order"""
    mentions: list[Mention]


class AccidentExtraction(BaseModel):
    """All located entities of one document"""
    doc_id: str
    model_version: str
    entities: list[LocatedEntity]


class NormalizedEntity(LocatedEntity):
    """An entity with its matching key"""
    normalized: str | float | None      # cleaned name, kilometre value for kilometre posts, None when unnormalizable


class NormalizedExtraction(AccidentExtraction):
    """An extraction whose entities carry matching keys"""
    entities: list[NormalizedEntity]
