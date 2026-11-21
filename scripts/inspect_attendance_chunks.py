import chromadb
client = chromadb.PersistentClient(path="data/chroma")
coll = client.get_collection("institutional_knowledge")
res = coll.get(include=["documents", "metadatas"])
for doc_id, doc_text, meta in zip(res["ids"], res["documents"], res["metadatas"]):
    if "attendance" in doc_id.lower() or "att" in doc_id.lower():
        print(f"ID: {doc_id}")
        print(f"Meta: {meta}")
        print(f"Text:\n{doc_text}\n{'-'*40}")
