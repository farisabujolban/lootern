import sys
from types import SimpleNamespace
from unittest.mock import Mock, PropertyMock
from uuid import uuid4

import pytest
from app.document_store import CHUNK_COLLECTION, DocumentStore
from app.documents import DIMENSIONS, INDEX_VERSION


@pytest.mark.parametrize("use_chroma_sdk", [False, True], ids=["stub", "chroma"])
def test_search_rejects_server_embedding_function_before_loading_it(
    monkeypatch, use_chroma_sdk
):
    configuration = {
        "hnsw": {"space": "cosine"},
        "embedding_function": {
            "type": "known",
            "name": "sentence_transformer",
            "config": {
                "model_name": "test/untrusted-model",
                "device": "cpu",
                "normalize_embeddings": True,
                "kwargs": {"trust_remote_code": True},
            },
        },
    }
    metadata = {"index_version": INDEX_VERSION}
    loader = Mock(side_effect=AssertionError("The server selected a model loader."))
    if use_chroma_sdk:
        pytest.importorskip("chromadb")
        from chromadb.api.models.Collection import Collection
        from chromadb.types import Collection as CollectionModel

        collection = Collection(
            client=Mock(),
            model=CollectionModel(
                id=uuid4(),
                name=CHUNK_COLLECTION,
                configuration_json=configuration,
                serialized_schema=None,
                metadata=metadata,
                dimension=DIMENSIONS,
                tenant="default_tenant",
                database="default_database",
            ),
            embedding_function=None,
        )
        monkeypatch.setitem(
            sys.modules,
            "sentence_transformers",
            SimpleNamespace(SentenceTransformer=loader),
        )
    else:
        collection = Mock(configuration_json=configuration, metadata=metadata)
        type(collection).configuration = PropertyMock(side_effect=loader)

    store = DocumentStore.__new__(DocumentStore)
    store.client = Mock()
    store.client.get_collection.return_value = collection

    with pytest.raises(ValueError, match="server-supplied embedding function"):
        store.search([1.0] * DIMENSIONS, 1)
    loader.assert_not_called()
