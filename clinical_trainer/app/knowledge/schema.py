"""Node and edge types of the knowledge graph (AI backbone design, 'Knowledge representation').

Option C (Doha, 18 Dec): the graph is built by an LLM from the lectures (`llm_graph.build_llm_graph`, run with
`python -m scripts.build_knowledge --llm`). Until that has been run with a real key, `case_graph.build_from_case`
derives the same node and edge types from the reviewed Case 1 blueprint as a fallback, so retrieval, the agent
and the tests run on real structure today. A supervisor's disease map (`load_disease_map`) can still be loaded.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

NodeType = Literal["disease", "finding", "investigation", "result", "action", "complication", "context", "chunk",
                   "image", "lecture"]
EdgeType = Literal[
    "PRESENTS_WITH", "SHOWS", "DIAGNOSED_BY", "INDICATED_IN", "ACCEPTABLE_IN", "CONTRAINDICATED_IN", "NOT_USEFUL_IN",
    "MIMICS", "COMPLICATES", "MENTIONS", "HAS_CONTEXT",
    "SUGGESTS", "IS_A", "FROM_LECTURE",  # lecture images: Image -IS_A-> Investigation, -FROM_LECTURE-> Lecture
    "TREATED_BY", "CAUSES",  # option C: relations the LLM extracts from the lectures (knowledge/llm_graph.py)
]


class Node(BaseModel):
    id: str
    type: NodeType
    name: str
    synonyms: list[str] = Field(default_factory=list)
    props: dict[str, Any] = Field(default_factory=dict)


class Edge(BaseModel):
    source: str
    target: str
    type: EdgeType
    props: dict[str, Any] = Field(default_factory=dict)  # stage, grade, severity, lecture, page, evidence, provenance
    reviewed_by: str | None = None


class DiseaseMap(BaseModel):
    """The shape the supervisor's disease map is converted into."""

    version: str
    nodes: list[Node]
    edges: list[Edge]

    @model_validator(mode="after")
    def _check(self) -> "DiseaseMap":
        ids = {n.id for n in self.nodes}
        if len(ids) != len(self.nodes):
            raise ValueError("duplicate node ids")
        for e in self.edges:
            if e.source not in ids or e.target not in ids:
                raise ValueError(f"edge {e.source} -{e.type}-> {e.target} points to an unknown node")
        return self
