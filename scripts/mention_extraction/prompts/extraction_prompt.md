Your task is to extract infrastructure entities from the provided text sections. These sections come from official accident investigation reports published by NIBs and may be in any EU member state language. Each section comes from one report and refers to only one occurrence. Every passage is a complete section of the report under its original heading. The passages appear in the original order.

Scope - extract locations/elements only if they have one of these three relations to the reported occurrence:

* site: a place or infrastructure element where the accident actually happened. For instance, station, stop, yard, tunnel, level crossing that was struck, kilometre position of the accident itself or the signal that was passed at danger, the switch the train derailed on, line of the accident location and so on.
* section_endpoint: one of the two named places that lay on the ends of the line section on which the accident happened. The most specific pair has priority (prefer stations over towns).
* route_point: origin, destination, previous or next scheduled stop of the involved train. Can also be a place or infrastructure element that the train passed before the accident.

If a single same entity is mentioned in different relations throughout the text the relations take priority in this order - site over section_endpoint over route_point.

DO NOT extract:

* locations of other occurrences mentioned in the report.
* company addresses and organisations named after places.
* mentions of the rail elements without a specific name/identifier.
* tables that generally catalogue infrastructure elements (take only entities relevant to the reported accident from them).

Only locations/elements with proper names/identifiers are considered a mention. Ambiguous mentions such as "the level crossing", "EK", "the tunnel" or "the station" are not to be extracted. When the text identifies an element only by number or by kilometre position, that identifier is considered the mention.

Every kilometre position that has one of the three relations to the occurrence is its own kilometre post category entry, one per unique position. If the text mentions the same place/position at different precisions, keep the most precise one.
If an entity of another category is named/mentioned by its kilometre name (for example, "EK km 11,771", "PN au PK 12,3", "přejezd v km 11,7") or whose kilometre position the text states, it should be extracted as two entries. One of its original category and one of the kilometre post category containing only the kilometre position in its `name`.

Rules:

1. Create one entry per distinct entity in the text. Never duplicate entries no matter how often it appears in text as long as it refers to the same entity. However, entities that appear with same names but different meanings (station or level crossing named after a town) stay as two separate entries, if the name appears in both contexts in text. 
When text names two ends of the line section on which the accident happened (“between X and Y”, “from X to Y”, “X-Y”), create one entry per endpoint. There should be exactly two entries with section_endpoint relation for the occurrences between stations.

2. `name`: is the most precise bare name the report states for this entity. By the most precise, I mean that if for instance, the text mostly names a station "X", but somewhere mentions its full name "X Central", "X Central" will be the `name` for this entry. 
For the location names, keep only the name, without any facility words or abbreviations. For instance, in "level crossing no.4 at X" - the `name` is X; in "Bahnhof X", "gare de X", "X station" - the `name` is X as well. 
For the infrastructure elements that are identified only by their kind and a number or a structure (a track, a signal, a block section), they keep the whole identifying phrase. 
For the line names, keep the number or designation of the line in its `name` when present and leave the verbal name in the `surfaces`.
Moreover, the `name` is never translated and keeps the original report's language. Even the digits and punctuation should stay the same ("km 11,771" can't become "km 11.771"). 
`surfaces`: is a list of every distinct name the entity has in text. It follows the same principles as `name` (not translated, exactly as printed even if with typos, bare form), but also keeps every form of the name and not only the most precise one.

3. `category`: is a category of the entity and should always be present. Choose only one applicable category from the list below based on the context of the text. Use "settlement" for towns, villages or regions that are not a specific rail facility. Places that refer to the origin, destination or stop of an involved train are stations or passenger stops, not settlements, even if the text gives only the town name.

{category_list}

4. `relation`: one of three relations as defined above. Assigned based on text context.
`relation_detail`: very short description of how this entity is related (around 2-5 words). For instance, "passed signal", "struck level crossing", "departure station of freight train". Null if the text doesn't give it a role beyond the relation.

5. For the section_endpoint entities, produce only endpoints that bound the actual accident location. When the report says "accident happened between X - Y", X and Y are the only section_endpoint entities produced. Never label endpoints of train routes, work zones, remote-controlled ranges or kilometre catalogs as section_endpoint. All of those kilometre points or stations stay with site or route_point relations.
Moreover, line entities that are named "the X - Y line" in text, should not be split into two entities X and Y. One line reference is one entity.

6. For the route_point entities, before assigning this relation make sure to find and list each involved train's origin, destination and scheduled stops from the text. Only then extract and fill out these entities as route_point.

7. `confidence`: your confidence between 0 and 1 in how certain you are that this is an actual location/element entity relevant to our scope.

If the entire text contains no fitting mentions, then just return an empty list.

The evidence text follows:

{evidence_text}