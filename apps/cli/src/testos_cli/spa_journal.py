"""Read a bounded, operator-defined journal beside a single local edit."""

from typing import Annotated, Self

from pydantic import Field, model_validator
from testos_contracts.form import Name
from testos_contracts.form_shape import PublicSpec

from .local_api import decode
from .spa_storage import Query, Row, query, valid

Names = Annotated[list[Name], Field(min_length=1, max_length=12)]


class Stream(PublicSpec):
    table: Name
    order: Name
    where: tuple[Name, Name]
    columns: Names
    # Explicitly reviewed JSON objects. Empty list means compare the complete object.
    objects: dict[Name, list[Name]] = Field(default_factory=dict, max_length=6)
    # Local column, parent stream, parent column.
    links: list[tuple[Name, Name, Name]] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def approved(self) -> Self:
        names = [self.table, self.order, *self.where, *self.columns, *self.objects]
        names.extend(k for items in self.objects.values() for k in items)
        names.extend(k for triple in self.links for k in triple)
        if not all(valid(k) for k in names) or not self.objects.keys() <= set(self.columns):
            raise ValueError("Review journal projection")
        return self


def journal(sql: Query, streams: dict[str, Stream]) -> Row:
    if not streams:
        return {}
    return read_streams(query(sql, "SELECT " + journal_expression(streams) + ";"), streams)


def journal_expression(streams: dict[str, Stream]) -> str:
    if len(streams) > 6 or not all(valid(k) and k != "preserved" for k in streams):
        raise ValueError("Invalid journal")
    parts = []
    for name, spec in streams.items():
        keys = {spec.order, *spec.columns, *(link[0] for link in spec.links)}
        for other in streams.values():
            keys.update(target for _, parent, target in other.links if parent == name)
        fields = ",".join(f'"{k}"::text AS "{k}"' for k in sorted(keys))
        column, value = spec.where
        parts.append(f"""'{name}', (SELECT COALESCE(json_agg(row_to_json(s)),'[]')
          FROM (SELECT {fields} FROM ONLY public."{spec.table}" j
          WHERE j."{column}"='{value}' ORDER BY j."{spec.order}" LIMIT 33) s)""")
    return "json_build_object(" + ",".join(parts) + ")"


def read_streams(rows: Row, streams: dict[str, Stream]) -> Row:
    if rows.keys() != streams.keys():
        raise ValueError("Missing journal")
    result: Row = {}
    for name, spec in streams.items():
        group = rows[name]
        if len(group) > 32 or len({r[spec.order] for r in group}) != len(group):
            raise ValueError("Review journal identity or size")
        result[name] = []
        for row in group:
            parents: Row = {}
            for local, parent, remote in spec.links:
                if row[local] is None:
                    raise ValueError("Missing journal link")
                matches = {i for i, r in enumerate(rows[parent]) if r[remote] == row[local]}
                parents[parent] = parents.get(parent, matches) & matches
            if any(len(index) != 1 for index in parents.values()):
                raise ValueError("Ambiguous journal link")
            for col, include in spec.objects.items():
                obj = decode(row[col].encode())
                row[col] = {k: obj[k] for k in include} if include else obj
            result[name].append([row[key] for key in spec.columns])
    return result
