# 도구 경계 재설계안 (초안, 12-06) — 에이전트가 도구를 헷갈리지 않게

> 상태: **제안**. 확인 전에는 코드를 고치지 않는다. 결정할 것은 맨 끝 "정할 것"에 있다.

## 1. 지금 무엇이 문제인가 (측정 근거)

계획 정답지 94문항(운영 66 + 초안 28)에서 Haiku 4.5는 72개를 맞혔다. 틀린 22개 중 Sonnet 4.6은 12개를 맞혔다(각 1회 측정).
Haiku가 틀린 방식은 네 갈래로 모인다. 모두 **설계가 모델에게 맡긴 추론**에서 나온다.

| 갈래 | 예(정답지 id) | 설계 쪽 원인 |
|---|---|---|
| 낱말이 겹치는 도구를 고르고 조건을 놓침 | '값의 **공백**이 많은 굴뚝 5개' → 굴뚝 하나용 gaps(P35) · '**가동중지** 많은 굴뚝' → 값 순위(P33) | 같은 주제(수신·결측·상태)가 **도구 5개**(reception·excluded·gaps·last_ok·first_seen)에 흩어져 있고, '하나용/여러 곳용' 구분이 설명 문장 속에 묻혀 있다 |
| 확신이 없으면 안전한 출구로 | '춘천 굴뚝 몇 개' → find(P29) · '강원도 배출 현황' → 폼(P54) · 'gatsox' → find(P63) | find·request_form·cannot이 늘 함께 보이는 선택지라 '모르면 여기로'가 된다 |
| 계산해서 채울 칸 대신 가까운 선택지 | '**4일** 평균' → 최근 2~3일(P41) · '**광잉** 포스코' → '포스코'만(P49) | 시간 칸이 period·date·date_from·date_to·time_from·time_to·days **7개**. 모델이 말을 칸으로 '계산'해야 한다 |
| '내 분야 부분만' 맡기 | '굴뚝 17 값 + 조치' → 법령 Agent가 넘김(B10) | 분야를 나눠 Agent마다 부분 책임을 맡겼다 |

구조 쪽 사실:
- 데이터 Agent는 도구 25개를 디스패처 `q` 하나로 받고, 설명은 **짧은 한 줄 25개를 이어 붙인 글**이다. '언제 쓰고 언제 안 쓰는지'를 적은 긴 설명(llm_schema.TOOL_DOCS)은 분야를 나눈 뒤 모델에게 가지 않는다.
- 선택 칸이 약 40개라 Bedrock의 엄격한 도구 사용(strict: 선택 칸 24개 이하)을 못 켰다. 그래서 '자기 목록에 없는 도구'(데이터 Agent가 AI 판정)를 모델이 낼 수 있었다.
- 도구는 **화면 카드** 단위로 생겼다(카드 전용 기능 10개를 12-05에 그대로 열었다). 사용자가 묻는 말 단위가 아니다.

## 2. 설계 원칙

1. **사용자의 말 하나에 도구 하나.** '끊김·공백·미수신·가동중지·점검·값 없음'은 한 집('자료 문제')으로. 같은 말이 두 도구 설명에 나오지 않게 한다.
2. **첫 갈림은 대상 크기로.** 도구 이름 자체가 '굴뚝 하나' / '여러 굴뚝(범위)' / '사업장'을 말한다. 이름을 말했는지는 문장에서 분명히 보인다(Haiku가 잘하는 판단).
3. **모델은 말을 옮기고, 코드는 계산한다.** '최근 4일'·'어제 오후'는 모델이 정해진 모양으로 옮기고(`when`), 날짜 범위 계산은 코드가 한다(이미 있는 날짜표 계산을 쓴다). 칸을 늘리지 않는다.
4. **출구는 좁게.** find는 '어디 있어·어떤 사업장이 있어'를 물을 때만. 대상을 몰라 여는 폼은 모델이 고르지 않고 코드가 연다(굴뚝 하나 도구를 이름 없이 부르면 이미 코드가 폼을 연다).
5. **실행 층은 그대로.** 새 도구는 지금의 도구·카드(plan_call HANDLERS, 카드 카탈로그)로 **번역만** 한다. 조회 SQL·답 문장(render)·기록 형식은 바꾸지 않는다.
6. **엄격 모드를 켤 수 있는 크기.** 도구마다 자기 칸만(선택 칸 24개 이하) → strict로 도구 이름·허용 값을 Bedrock이 강제한다.

## 3. 제안 도구 묶음 (25개 → 14개)

| 새 도구 | 사용자의 말 | 지금 도구(번역 대상) | 핵심 칸 |
|---|---|---|---|
| **여러 굴뚝** | | | |
| `top_stacks` | 가장 높은·낮은 N곳, 순위, 비율 높은 곳 | rank | metric(value·ratio), stat(max·mean…), direction, top_n, when, where |
| `over_limit` | 기준 넘은·가까운 곳, 초과 몇 번, 밤사이 새로 넘은 곳 | attention · exceed_history(여럿) · overnight | kind(now·count·new_since), threshold, when, where |
| `count_stacks` | 몇 개, 현황, 지역별·사업장별로 | signal | group_by, where |
| `data_problems` | 끊김·공백·미수신·가동중지·점검·보수·값 없음이 많은 곳, 안 들어온 곳 | reception(missing·rate) · excluded(status) | problem(no_data_now·low_rate·stopped·inspection·maintenance·null_value), when, where, top_n |
| `hour_pattern` | 주로 몇 시에 | hour_pattern | when, where(하나도 가능) |
| `soon_over` | 곧 넘을 곳, 경고·주의 단계인 곳(AI) | forecast | where, top_n |
| **굴뚝 하나** (name 필수) | | | |
| `stack_number` | 지금 값, 기간 평균·최고·최저, 기준까지 여유, 가장 높았던 시각 | value · margin | stat(now·mean·max·min·median·stddev·margin·peak_time), when |
| `stack_trend` | 추이, 그래프, 어떻게 변했어 | trend | when |
| `stack_overview` | 막연히 '어때', '요약' | stack_summary | — |
| `stack_data` | 왜 비었어, 마지막 정상, 언제부터 자료가, 측정기 이상 | gaps · last_ok · first_seen · device_suspect | ask(why_empty·last_ok·first_seen·device), when |
| `stack_exceed` | 이 굴뚝 초과 몇 번·얼마나 이어졌어 | exceed_history(하나) · exceed_duration | ask(count·duration), when |
| `ai_judgment` | 판정·단계·왜 경고·1시간 뒤 | decision_status | view(status·cause) |
| **비교·사업장·기타** | | | |
| `compare` | 어제랑 오늘, 이 굴뚝이랑 저 굴뚝 | compare | a·b(기간 또는 이름) |
| `site_stacks` | ○○(들) 굴뚝들, 사업장 굴뚝 표, 사업장 정보 | site_view · site_info | show(values·info), when |

그 밖: `month_card`·`complaint`·`region_compare`·`status_help`는 운영 질문에 거의 없어(정답지 0~1문항) **카드로만** 두고 모델 목록에서 뺀다(물으면 cannot(unsupported) + 그 카드 열기). `find`는 '어디 있어·어떤 사업장'일 때만 남긴다.

공통 칸(모든 도구 같은 이름·같은 뜻):
- `where`: {name} 또는 {region} 또는 {names: 여러 사업장} 또는 {favorites} — 지금의 scope·name·region·sites_named를 하나로.
- `when`: {latest} · {day: 어제|오늘|YYYY-MM-DD} · {last_days: N} · {this: week|month} · {last: month} · {from,to,(time_from,time_to)} — 지금의 period·date·date_from·date_to·time_*·days 7개를 하나로. 코드가 날짜 범위로 바꾼다.
- `pollutant`: 말했을 때만.
- `then`(연쇄): 목록 도구에만 유지.

## 4. 검토한 다른 길 (장단점)

| 방안 | 내용 | 장점 | 단점·위험 | 판단 |
|---|---|---|---|---|
| A. 도구 경계 재설계(위 3절) | 말 단위 14개, 대상 크기로 첫 갈림 | 혼동 쌍을 구조로 없앤다. strict 가능 | 번역 층·시험 손질(약 2~3일) | **권장(핵심)** |
| B. 2단계 고르기 | 먼저 묶음(여러 굴뚝·하나·사업장·법령) → 그 묶음 도구만 보이고 다시 | 한 번에 보는 선택지가 5개 안팎 | 호출 +1(지연 0.5~1초), 단계 사이 정보 손실 | A로 부족할 때 |
| C. 뜻 뽑기 → 코드가 도구로 | 모델은 대상·주제·기간·조건만 정해진 칸에 뽑고, 코드가 도구를 정한다 | Haiku가 잘하는 '뽑기'만 시킨다 | 주제 목록이 결국 도구 목록과 같아진다. 코드가 뜻을 정한다는 비판(12-05 원칙)에 가까워짐 | A의 `when`·`where`에만 부분 적용 |
| D. 분야 Agent 합치기 | 판정(도구 2개)을 데이터 Agent에 넣고, Supervisor는 법령/데이터만 가름 | '내 부분만' 부담·넘김 결함이 준다 | 데이터 Agent 도구 +1 | **A와 함께 권장** |
| E. 데이터 Agent만 Sonnet 4.6 | 어려운 고르기만 큰 모델 | 실패 22 중 12 해결(실측) | 질문당 비용 약 3배, 지연 미측정 | A 측정 후 남는 실패가 크면 |
| F. 예시 붙이기 | 도구마다 운영 질문 예 2~3개 | 싸고 효과 빠름 | 정답지와 겹치면 점수만 오른다(과적합) | 정답지와 겹치지 않는 예만 |
| G. 규칙 문장 덧대기 | 실패마다 한 줄 | — | 12-05에 버리기로 한 방식 | 하지 않음 |

## 5. 혼동이 어떻게 사라지나 (지금 실패에 대어 보기)

| 실패 | 새 구조에서 |
|---|---|
| 공백 많은 굴뚝 → gaps | '공백'은 `data_problems`(여러 곳)와 `stack_data`(하나)에만 있다. 이름이 없으니 여러 곳 → `data_problems` |
| 가동중지 많은 굴뚝 → 값 순위 | '가동중지'는 `data_problems.problem=stopped` 한 곳에만 있다. `top_stacks` 설명에는 '값·비율 순위만, 상태·끊김은 data_problems'라고 경계만 적는다 |
| 끊김 → 미수신 목록 | 같은 도구 안의 problem 값(low_rate vs no_data_now) 차이로 줄어든다(틀려도 같은 도구) |
| 춘천 굴뚝 몇 개 → find | '몇 개·현황'은 `count_stacks`. find 설명은 '어디 있어·어떤 사업장'만 |
| 강원 현황 → 폼 | 폼은 모델 선택지에 없다 → `count_stacks(where.region=강원)` |
| 4일 평균 → 2~3일 | `when.last_days=4`를 옮겨 쓰기만 한다 |
| 굴뚝 17 값 + 조치 → 법령 넘김 | D(합치기)와는 무관하게 법령은 Supervisor가 '조치' 말로 law를 붙인다(지금도 code_route가 law+data). 법령 Agent는 넘기지 말고 조치 부분만 — 넘김 규칙을 '질문에 기준·조치·처분 말이 있으면 넘기지 않는다'로 좁힌다 |

## 6. 진행과 측정 (비용은 그때마다 따로 알린다)

1. 번역 층 + 새 도구 정의를 **스위치 뒤에** 만든다(`AGENT_TOOLS=v2`, 기본은 지금 그대로). 코드 시험(무료): 새 도구 → 옛 도구 번역이 정답지 94문항의 정답 계획을 모두 표현하는지.
2. Haiku 4.5로 정답지 94문항 계획 측정(지금과 같은 채점, 약 $0.25~0.45). 지금 72/94와 비교. 갈래별(위 4갈래) 실패 수도 함께.
3. 운영 질문 절반만 보고 설명을 다듬고, 나머지 절반으로 확인(과적합 막기).
4. 남는 실패가 크면 E(데이터 Agent만 Sonnet)를 같은 정답지로 비교.
5. 발표(12-17) 전 마감: 12-10까지 측정, 12-11 이후는 고정.

## 7. 정할 것

1. 도구 묶음 14개(3절) — 묶는 방식·이름이 사용자의 말과 맞는가. 특히 `data_problems`(수신·상태 묶음)와 `site_stacks`(사업장 굴뚝 표 + 정보).
2. 카드로만 둘 도구(월 성적표·민원·지역 비교·상태 코드 뜻) — 모델 목록에서 빼도 되는가.
3. 판정 Agent를 데이터 Agent에 합치기(D).
4. 폼을 모델 선택지에서 빼고 코드가 여는 것(대상 없는 굴뚝 하나 도구 → 폼 + 사과).
5. 진행 순서와 마감(6절).
