"""Text vectors for retrieval.

The only embedder built in is CHAR-NGRAM-HASH: a sparse vector of hashed
character n-grams (3 to 5 characters inside each word, plus the whole word).
It is NOT a neural or "semantic" embedding. It does not know that two different
words mean the same thing, and it cannot match a Hindi query to an English
passage. What it adds over exact keyword matching is tolerance for spelling,
transliteration and word-form differences (nakshatra / nakshatras / naksatra,
ayanamsha / ayanamsa), in any script, with no model download and no data
leaving the machine.

A neural embedding model can be added later behind the same `Embedder`
interface; vectors are tagged with the model name, and vectors from different
models are never compared with each other.
"""
from __future__ import annotations

import math
import unicodedata
import zlib
from array import array
from typing import Protocol

SparseVector = dict[int, float]


class Embedder(Protocol):
    name: str
    dimension: int

    def embed(self, text: str) -> SparseVector: ...


def words(text: str) -> list[str]:
    """Case-folded words. Letters, combining marks (needed for Indic vowel signs) and digits
    stay inside a word; everything else separates words."""
    out, current = [], []
    for ch in unicodedata.normalize("NFKC", text).casefold():
        if unicodedata.category(ch)[0] in "LMN":
            current.append(ch)
        elif current:
            out.append("".join(current))
            current = []
    if current:
        out.append("".join(current))
    return out


class CharNgramHashEmbedder:
    name = "char-ngram-hash-v1"
    dimension = 65536  # large enough that two different n-grams rarely share a slot
    NGRAMS = (3, 4, 5)

    def features(self, text: str) -> dict[str, int]:
        counts: dict[str, int] = {}
        for word in words(text):
            marked = f"<{word}>"
            grams = {f"w:{word}"}
            for n in self.NGRAMS:
                grams.update(marked[i:i + n] for i in range(len(marked) - n + 1))
            for g in grams:
                counts[g] = counts.get(g, 0) + 1
        return counts

    def embed(self, text: str) -> SparseVector:
        vec: SparseVector = {}
        for gram, count in self.features(text).items():
            idx = zlib.crc32(gram.encode("utf-8")) % self.dimension
            vec[idx] = vec.get(idx, 0.0) + 1.0 + math.log(count)
        return normalise(vec)


def normalise(vec: SparseVector) -> SparseVector:
    norm = math.sqrt(sum(v * v for v in vec.values()))
    return {i: v / norm for i, v in vec.items()} if norm else {}


def cosine(a: SparseVector, b: SparseVector) -> float:
    """Dot product of two already-normalised sparse vectors."""
    if len(a) > len(b):
        a, b = b, a
    return sum(v * b[i] for i, v in a.items() if i in b)


def pack(vec: SparseVector) -> tuple[bytes, bytes]:
    idx = sorted(vec)
    return array("H", idx).tobytes(), array("f", [vec[i] for i in idx]).tobytes()


def unpack(indices: bytes, weights: bytes) -> SparseVector:
    idx, val = array("H"), array("f")
    idx.frombytes(indices)
    val.frombytes(weights)
    return dict(zip(idx, val))


DEFAULT = CharNgramHashEmbedder()
