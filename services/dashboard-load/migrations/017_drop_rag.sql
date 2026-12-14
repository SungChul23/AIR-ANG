-- RAG 문서 벡터 공간(rag 스키마·pgvector)을 지운다.
-- 004에서 D 앱용으로 rag.doc_chunk를 만들었지만, RAG는 Bedrock 지식 기반 + OpenSearch(rag-docs)로 갔고(spec 016)
-- 이 표는 한 번도 채워지지 않았다. 비어 있는 표라 지워도 잃는 데이터가 없다.
-- 001·004는 이미 적용된 파일이라 고치지 않고, 이 파일로 지운다(새 DB도 001→004→017 순서로 같은 결과).
DROP SCHEMA IF EXISTS rag CASCADE;
DROP EXTENSION IF EXISTS vector;
