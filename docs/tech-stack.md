# 기술 스택 전체

[← 메인 README](../README.md)

버전까지 적은 전체 목록입니다.

## ☁️ AWS (30여 개 서비스, Terraform 스택 16개)

| 분야 | 아이콘 | 서비스 |
|---|---|---|
| 저장 | <img src="assets/stack/aws/s3.svg" width="28" alt="Amazon S3" title="Amazon S3"> | S3 (원본·EDA·추론·문서·로그·현황판·연기·상태 파일) |
| 수집·예약 | <img src="assets/stack/aws/lambda.svg" width="28" alt="AWS Lambda" title="AWS Lambda"> <img src="assets/stack/aws/eventbridge.svg" width="28" alt="Amazon EventBridge Scheduler" title="Amazon EventBridge Scheduler"> <img src="assets/stack/aws/sqs.svg" width="28" alt="Amazon SQS" title="Amazon SQS"> | Lambda (20여 개), EventBridge Scheduler, SQS (DLQ) |
| 처리 | <img src="assets/stack/aws/glue.svg" width="28" alt="AWS Glue" title="AWS Glue"> <img src="assets/stack/aws/athena.svg" width="28" alt="Amazon Athena" title="Amazon Athena"> <img src="assets/stack/aws/step-functions.svg" width="28" alt="AWS Step Functions" title="AWS Step Functions"> | Glue (Spark 5.0·6.0, Data Catalog, 크롤러), Apache Iceberg, Athena, Step Functions |
| ML | <img src="assets/stack/aws/sagemaker.svg" width="28" alt="Amazon SageMaker" title="Amazon SageMaker"> | SageMaker (학습 잡, 서버리스 추론 엔드포인트) |
| AI | <img src="assets/stack/aws/bedrock.svg" width="28" alt="Amazon Bedrock" title="Amazon Bedrock"> | Bedrock (Claude Haiku 4.5, Claude Sonnet 4.6, Titan Embeddings V2), Knowledge Bases, Guardrails |
| 검색·로그 | <img src="assets/stack/aws/opensearch.svg" width="28" alt="Amazon OpenSearch Service" title="Amazon OpenSearch Service"> <img src="assets/stack/aws/firehose.svg" width="28" alt="Amazon Data Firehose" title="Amazon Data Firehose"> <img src="assets/stack/aws/cloudwatch.svg" width="28" alt="Amazon CloudWatch" title="Amazon CloudWatch"> | OpenSearch Service 2.19, Data Firehose, CloudWatch (로그·알람·구독 필터) |
| 서빙 | <img src="assets/stack/aws/rds.svg" width="28" alt="Amazon RDS" title="Amazon RDS"> <img src="assets/stack/aws/ec2.svg" width="28" alt="Amazon EC2" title="Amazon EC2"> <img src="assets/stack/aws/ec2-auto-scaling.svg" width="28" alt="EC2 Auto Scaling" title="EC2 Auto Scaling"> <img src="assets/stack/aws/elb.svg" width="28" alt="Elastic Load Balancing" title="Elastic Load Balancing"> <img src="assets/stack/aws/ecr.svg" width="28" alt="Amazon ECR" title="Amazon ECR"> <img src="assets/stack/aws/cloudfront.svg" width="28" alt="Amazon CloudFront" title="Amazon CloudFront"> <img src="assets/stack/aws/route53.svg" width="28" alt="Amazon Route 53" title="Amazon Route 53"> <img src="assets/stack/aws/acm.svg" width="28" alt="AWS Certificate Manager" title="AWS Certificate Manager"> <img src="assets/stack/aws/cognito.svg" width="28" alt="Amazon Cognito" title="Amazon Cognito"> <img src="assets/stack/aws/waf.svg" width="28" alt="AWS WAF" title="AWS WAF"> <img src="assets/stack/aws/ivs.svg" width="28" alt="Amazon IVS" title="Amazon IVS"> | RDS PostgreSQL 16, EC2 Auto Scaling, ALB, ECR, CloudFront, Route 53, ACM, Cognito, WAF, IVS |
| 운영 | <img src="assets/stack/aws/quicksight.svg" width="28" alt="Amazon Quick Sight" title="Amazon Quick Sight"> <img src="assets/stack/aws/sns.svg" width="28" alt="Amazon SNS" title="Amazon SNS"> <img src="assets/stack/aws/budgets.svg" width="28" alt="AWS Budgets" title="AWS Budgets"> <img src="assets/stack/aws/cost-explorer.svg" width="28" alt="AWS Cost Explorer" title="AWS Cost Explorer"> | Amazon Quick (SPICE), SNS, Budgets, Cost Explorer |
| 네트워크·보안 | <img src="assets/stack/aws/vpc.svg" width="28" alt="Amazon VPC" title="Amazon VPC"> <img src="assets/stack/aws/iam.svg" width="28" alt="AWS IAM" title="AWS IAM"> <img src="assets/stack/aws/systems-manager.svg" width="28" alt="AWS Systems Manager" title="AWS Systems Manager"> <img src="assets/stack/aws/secrets-manager.svg" width="28" alt="AWS Secrets Manager" title="AWS Secrets Manager"> <img src="assets/stack/aws/kms.svg" width="28" alt="AWS KMS" title="AWS KMS"> | VPC (NAT·보안그룹·엔드포인트), IAM (최소 권한·GitHub OIDC), SSM Parameter Store, Secrets Manager, KMS |

<sub>아이콘: <a href="https://aws.amazon.com/architecture/icons/">AWS Architecture Icons</a> (2025-07-31 패키지)</sub>

## 🧪 언어·데이터·ML

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![SQL](https://img.shields.io/badge/SQL-4479A1?logo=postgresql&logoColor=white)
![Apache Spark](https://img.shields.io/badge/Apache%20Spark-E25A1C?logo=apachespark&logoColor=white)
![Apache Iceberg](https://img.shields.io/badge/Apache%20Iceberg-4E8EE9)
![Apache Kafka](https://img.shields.io/badge/Apache%20Kafka-231F20?logo=apachekafka&logoColor=white)
![Apache Airflow](https://img.shields.io/badge/Apache%20Airflow-017CEE?logo=apacheairflow&logoColor=white)
![pandas](https://img.shields.io/badge/pandas-150458?logo=pandas&logoColor=white)
![CatBoost](https://img.shields.io/badge/CatBoost-FFCC00)
![LightGBM](https://img.shields.io/badge/LightGBM-02569B)
![XGBoost](https://img.shields.io/badge/XGBoost-189FDD)
![PyTorch](https://img.shields.io/badge/PyTorch-EE4C2C?logo=pytorch&logoColor=white)
![YOLO](https://img.shields.io/badge/YOLO11-111F68)
![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C)

## 🖥️ 서버·화면·인프라

![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![React](https://img.shields.io/badge/React-61DAFB?logo=react&logoColor=black)
![Vite](https://img.shields.io/badge/Vite-646CFF?logo=vite&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)
![Terraform](https://img.shields.io/badge/Terraform-844FBA?logo=terraform&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)

<details>
<summary>버전·세부</summary>

| 분야 | 기술 |
|---|---|
| 언어 | Python 3.11~3.13, TypeScript, SQL, HCL |
| 데이터 | PySpark 3.5.4 / 4.1.1, pandas 2.2, PyArrow, awswrangler, Parquet(zstd) |
| 로컬 스트리밍 | Kafka, Spark, MinIO, Docker Compose, Airflow |
| ML | CatBoost 1.2.10, LightGBM 4.6.0, XGBoost 3.4.1, scikit-learn, PyTorch(LSTM), SHAP |
| 비전·영상 | Ultralytics YOLO11, SAM 2, OpenCV, Label Studio, ffmpeg |
| 에이전트 | LangGraph(StateGraph), Bedrock Converse, psycopg 3 pool |
| API | FastAPI, Uvicorn, PyJWT |
| 화면 | React 18, Vite, zustand, framer-motion, react-oidc-context, 네이버 지도 |
| 시험 | pytest 1,922개, Vitest 894개, ruff |
| IaC·CI/CD | Terraform 1.15.8 (AWS provider 6.x, S3 backend + lockfile), GitHub Actions 12개 워크플로 + OIDC |
| 협업 | Spec Kit, Claude Code, Codex, GitHub, Notion, Slack |
</details>
