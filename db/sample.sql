PRAGMA foreign_keys = ON;  -- 연결할 때마다 켜야 REFERENCES를 검사한다

INSERT INTO persons (person_id, name) VALUES
  (1, '가상인물A'),
  (2, '가상인물B');

INSERT INTO project_types VALUES
  ('event', '특별·기념 행사', 1),
  ('regular', '정기 사업', 1),
  ('special', '대규모 콘텐츠·기록 사업', 1),   -- [변경] ADR 006: routine 삭제, special 추가
  ('urgent', '긴급 업무', 1);

-- [추가] 업무 분류 초기 데이터 (ADR 003, 목록은 최다정이 정함)
INSERT INTO work_categories VALUES
  ('meeting', '회의'),
  ('report', '보고'),
  ('study', '학습'),
  ('admin', '행정'),
  ('planning', '기획'),
  ('production', '제작'),
  ('event_ops', '행사 운영'),
  ('promotion', '홍보'),
  ('other', '기타');

-- [변경] ADR 010: project_pm 칸 삭제 → PM은 project_members (mcp_demo.sql)
INSERT INTO projects VALUES
  (1, '2026 전직원 하반기 워크숍', 'regular', '2026-11-15', '2026-12-15', 1, '2026-11-15'),
  (2, '2027 전직원 상반기 워크숍', 'regular', '2026-12-10', '2027-01-15', 1, '2026-12-10');
  -- [변경] ADR 006: '2026 11월 정산'(routine)은 프로젝트가 아님 → 삭제. 정산 줄은 프로젝트 없음 + admin

INSERT INTO project_aliases VALUES
  (1, 1, '전직원 워크숍'),
  (2, 2, '전직원 워크숍');

-- [변경] ADR 009: 출근·퇴근 칸 추가. 4번 기록은 미입력
INSERT INTO worklogs (log_id, person_id, work_date, raw_text, created_at, clock_in, clock_out) VALUES
  (1, 1, '2026-12-16', '작년도 워크샵 최종 참여 명단 정리, 참여자 선/후 설문 정리, 내년도 워크샵 식순지 출력, 11월 과 정산 내용 전달', '2026-12-16', '09:00', '18:00'),
  (2, 2, '2026-11-20', '워크숍 관련 결산 파일 전달 받아 회계 정리, 월말 과별 결산 파일 정리, 월말 보고서 작성', '2026-11-20', '08:30', '19:30'),  -- [수정] 닫는 따옴표
  (3, 1, '2026-12-12', '전직원 워크숍 장소 답사', '2026-12-12', '09:00', '13:00'),
  (4, 2, '2026-12-14', '주간보고서 작성, 직원 미팅, 기획 스터디', '2026-12-14', NULL, NULL);  -- [추가] 공통 업무만 있는 기록  -- [추가] 두 워크숍 기간이 겹치는 날 (R-02 "둘 이상")

-- [수정] 마지막 칸에 업무 분류 추가 (ADR 003)
INSERT INTO worklog_items VALUES
  (1, 1, 1, '작년도 워크샵 최종 참여 명단 정리', 'rule', 'admin'),
  (2, 1, 2, '참여자 선/후 설문 정리', 'rule', 'admin'),
  (3, 1, 3, '내년도 워크샵 식순지 출력', 'rule', 'event_ops'),
  (4, 1, 4, '11월 과 정산 내용 전달', 'rule', 'admin'),
  (5, 2, 1, '워크숍 관련 결산 파일 전달 받아 회계 정리', 'rule', 'admin'),
  (6, 2, 2, '월말 과별 결산 파일 정리', 'rule', 'admin'),
  (7, 2, 3, '월말 보고서 작성', 'rule', 'report'),
  (8, 3, 1, '전직원 워크숍 장소 답사', 'rule', 'event_ops'),
  (9, 4, 1, '주간보고서 작성', 'rule', 'report'),      -- [추가] 공통 업무
  (10, 4, 2, '직원 미팅', 'rule', 'meeting'),           -- [추가] 공통 업무
  (11, 4, 3, '기획 스터디', 'rule', 'study');           -- [추가] 공통 업무

-- [수정] 정확 일치가 아니면 exact 대신 alias/date, 확신도는 숫자, 사람이 판단한 행만 confirmed_by
INSERT INTO item_links VALUES
  (1, 1, 1, 'alias', 0.6, 'needs_check', NULL, '2026-12-16'),  -- "워크샵" 철자 다름 + 종료일 뒤 기록
  (2, 2, 1, 'date',  0.4, 'ask',         NULL, '2026-12-16'),  -- 프로젝트 이름 없음
  (3, 3, 2, 'alias', 0.6, 'needs_check', NULL, '2026-12-16'),  -- "내년도" + 철자 다름
  (4, 4, NULL, 'no_match', 0.85, 'auto',  NULL, '2026-12-16'),  -- [변경] ADR 006: 정산은 공통 업무
  (5, 5, 1, 'alias', 0.3, 'rejected',    2,    '2026-11-20'),  -- 사람이 거절
  (6, 6, NULL, 'no_match', 0.9, 'confirmed', 2,  '2026-11-20'),  -- [변경] ADR 006: 월말 결산은 공통 업무
  (7, 7, NULL, 'no_match', 0.9, 'confirmed', 2,  '2026-11-20'),
  (8, 8, 1, 'alias', 0.5, 'ask',         NULL, '2026-12-12'),  -- [추가] 후보 둘 → 둘 다 ask
  (9, 8, 2, 'alias', 0.5, 'ask',         NULL, '2026-12-12'),
  -- [추가] 공통 업무: 프로젝트 없음(NULL)으로 판단한 결과도 남긴다 → 평가에서 정답으로 셀 수 있게
  (10, 9, NULL, 'no_match', 0.9, 'auto',  NULL, '2026-12-14'),
  (11, 10, NULL, 'no_match', 0.9, 'auto', NULL, '2026-12-14'),
  (12, 11, NULL, 'no_match', 0.9, 'auto', NULL, '2026-12-14');
