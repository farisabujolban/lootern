import json
import sys
from types import SimpleNamespace
from unittest.mock import Mock, PropertyMock
from uuid import uuid4

import pytest
from app.document_store import CHUNK_COLLECTION, RECORD_COLLECTION, DocumentStore
from app.documents import DIMENSIONS, INDEX_VERSION, Page, chunks


@pytest.fixture
def server_embedding_function():
    return {
        "type": "known",
        "name": "sentence_transformer",
        "config": {
            "model_name": "test/untrusted-model",
            "device": "cpu",
            "normalize_embeddings": True,
            "kwargs": {"trust_remote_code": True},
        },
    }


@pytest.mark.parametrize("use_chroma_sdk", [False, True], ids=["stub", "chroma"])
def test_search_rejects_server_embedding_function_before_loading_it(
    monkeypatch, use_chroma_sdk, server_embedding_function
):
    configuration = {
        "hnsw": {"space": "cosine"},
        "embedding_function": server_embedding_function,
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
    store.client = Mock(get_collection=Mock(return_value=collection))

    with pytest.raises(ValueError, match="server-supplied embedding function"):
        store.search([1.0] * DIMENSIONS, 1)
    loader.assert_not_called()


@pytest.mark.parametrize("name", [CHUNK_COLLECTION, RECORD_COLLECTION])
@pytest.mark.parametrize("in_schema", [False, True], ids=["configuration", "schema"])
def test_import_rejects_server_embedding_function_before_writing(
    monkeypatch, tmp_path, name, in_schema, server_embedding_function
):
    chromadb = pytest.importorskip("chromadb")

    def fail_if_model_loads(**kwargs):
        pytest.fail(f"Chroma invoked the model loader with {kwargs!r}")

    monkeypatch.setitem(
        sys.modules,
        "sentence_transformers",
        SimpleNamespace(SentenceTransformer=fail_if_model_loads),
    )
    configuration = {"hnsw": {"space": "cosine"}}
    schema = None
    if in_schema:
        # The Rust engine accepts embedding functions on disabled schema indexes.
        # Chroma's Python SDK deserializes them when preparing writes.
        schema = {
            "defaults": {
                "float_list": {
                    "vector_index": {
                        "enabled": False,
                        "config": {"embedding_function": server_embedding_function},
                    },
                },
            },
            "keys": {
                "#embedding": {
                    "float_list": {
                        "vector_index": {
                            "enabled": True,
                            "config": {"space": "cosine"},
                        },
                    },
                },
            },
        }
    else:
        configuration["embedding_function"] = server_embedding_function

    with DocumentStore.__new__(DocumentStore) as store:
        client = store.client = chromadb.PersistentClient(path=str(tmp_path / "chroma"))
        store.setup()
        client.delete_collection(name)
        # Submit raw JSON to Rust without invoking a Python model during setup.
        client._server.bindings.create_collection(
            name,
            json.dumps(configuration) if schema is None else None,
            json.dumps(schema) if schema is not None else None,
            {"index_version": INDEX_VERSION} if name == CHUNK_COLLECTION else None,
            False,
            client.tenant,
            client.database,
        )
        pages = [Page(number=1, text="A guide to Hades.")]
        passages = chunks("doc", pages, lambda text: len(text.split()))
        encoder = Mock(embed_documents=Mock(return_value=[[1.0] * DIMENSIONS]))

        with pytest.raises(ValueError, match="server-supplied embedding function"):
            store.put("doc", "Guide", ".txt", pages, passages, encoder)

        for collection_name in (CHUNK_COLLECTION, RECORD_COLLECTION):
            assert (
                client.get_collection(collection_name, embedding_function=None).count()
                == 0
            )
