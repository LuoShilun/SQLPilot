import math
import re
from collections import Counter, deque
from dataclasses import dataclass

from .catalog import Catalog, Knowledge


def terms(text: str) -> list[str]:
    words = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    result = []
    for part in re.findall(r"[a-zA-Z]+\d*|\d+|[\u3400-\u9fff]+", words.lower()):
        if "\u3400" <= part[0] <= "\u9fff":
            result.extend(part)
            result.extend(part[i : i + 2] for i in range(len(part) - 1))
        else:
            result.append(part)
            if part.endswith("ies") and len(part) > 4:
                result.append(part[:-3] + "y")
            elif part.endswith("s") and len(part) > 3:
                result.append(part[:-1])
    return result


class BM25:
    def __init__(self, texts: list[str]):
        self.docs = [Counter(terms(text)) for text in texts]
        self.lengths = [sum(doc.values()) for doc in self.docs]
        self.average = sum(self.lengths) / max(1, len(self.docs)) or 1
        counts = Counter(term for doc in self.docs for term in doc)
        self.idf = {term: math.log1p((len(self.docs) - n + 0.5) / (n + 0.5)) for term, n in counts.items()}

    def scores(self, query: str) -> list[float]:
        query_terms = set(terms(query))
        return [
            sum(
                self.idf[term] * (2.5 * doc[term]) / (doc[term] + 1.5 * (0.25 + 0.75 * size / self.average))
                for term in query_terms if term in doc
            )
            for doc, size in zip(self.docs, self.lengths)
        ]


@dataclass(frozen=True)
class LinkedSchema:
    tables: tuple[str, ...]
    knowledge: tuple[Knowledge, ...]
    bridges: tuple[str, ...] = ()
    omitted: int = 0


class Retriever:
    def __init__(self, catalog: Catalog, documents: tuple[Knowledge, ...] = (), document_top_k: int = 3):
        self.catalog = catalog
        self.documents = documents
        self.document_top_k = document_top_k
        self.document_index = BM25([f"{document.keywords} {document.text}" for document in documents])
        self.names = [table.name for table in catalog.tables]
        aliases = {
            name: " ".join(doc.keywords for doc in catalog.knowledge if doc.tables == (name,))
            for name in self.names
        }
        self.table_index = BM25([
            f"{table.name} {table.name} {aliases[table.name]} "
            + " ".join(column.name for column in table.columns)
            for table in catalog.tables
        ])
        self.knowledge_index = BM25([f"{k.key} {k.keywords} {k.text}" for k in catalog.knowledge])
        self.graph = {name: set() for name in self.names}
        for link in catalog.relationships:
            if link.verified and link.left in self.graph and link.right in self.graph:
                self.graph[link.left].add(link.right)
                self.graph[link.right].add(link.left)

    def _path(self, source: str, target: str) -> tuple[str, ...]:
        visited = {source}
        queue = deque([(source,)])
        while queue:
            path = queue.popleft()
            if path[-1] == target:
                return path
            for node in sorted(self.graph[path[-1]] - visited):
                visited.add(node)
                queue.append((*path, node))
        return ()

    def retrieve(self, question: str, evidence: str, full: bool = False) -> LinkedSchema:
        if full:
            return LinkedSchema(tuple(self.names), ())
        table_scores = self.table_index.scores(f"{question} {evidence}")
        ranked = sorted(zip(self.names, table_scores), key=lambda item: (-item[1], item[0]))
        notes = sorted(zip(self.catalog.knowledge, self.knowledge_index.scores(question)),
                       key=lambda item: (-item[1], item[0].key))
        relevant = tuple(doc for doc, score in notes[:3] if score > 0 and (not notes or score >= notes[0][1] * 0.40))
        matches = sorted(zip(self.documents, self.document_index.scores(question)), key=lambda item: -item[1])
        relevant += tuple(doc for doc, score in matches[:self.document_top_k]
                          if score > 0 and score >= matches[0][1] * 0.55)
        if len(ranked) <= 6 or not ranked or ranked[0][1] == 0:
            return LinkedSchema(tuple(name for name, _ in ranked), relevant)
        if self.catalog.knowledge:
            focused = {name for name, score in ranked[:4] if score >= ranked[0][1] * .45}
            # Include the other end of a verified edge when a retrieved business note needs both tables.
            related = {table for note in relevant for table in note.tables
                       if self.graph.get(table, set()).intersection(focused, note.tables)}
            selected = tuple(name for name, _ in ranked if name in focused or name in related)
            return LinkedSchema(selected, relevant, omitted=len(ranked) - len(selected))
        first = [name for name, score in ranked[:5] if score > 0]
        selected = set(first)
        bridges = set()
        for name in first[1:]:
            bridges.update(self._path(first[0], name)[1:-1])
        selected.update(bridges)
        for name, _ in ranked:
            if len(selected) >= 9:
                break
            if name in self.graph[first[0]] or len(selected) < 6:
                selected.add(name)
        return LinkedSchema(tuple(name for name, _ in ranked if name in selected), relevant,
                            tuple(sorted(bridges - set(first))), len(ranked) - len(selected))
