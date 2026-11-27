-- AI 초안, 검토: 최다정 (2026-11-27)
-- MCP 데모·테스트용 조직 데이터. schema.sql + sample.sql 다음에 실행한다.
-- 가상조직: 기관(1) > 기획과(2) > 행사팀(3), 정산팀(4)
INSERT INTO persons (person_id, name) VALUES (3, '가상과장C');

INSERT INTO units VALUES
  (1, NULL, '기관', '가상재단', '2026-01-01', NULL),
  (2, 1, '과', '기획과', '2026-01-01', NULL),
  (3, 2, '팀', '행사팀', '2026-01-01', NULL),
  (4, 2, '팀', '정산팀', '2026-01-01', NULL);

INSERT INTO memberships (person_id, unit_id, membership_type, start_date, end_date) VALUES
  (1, 3, '주소속', '2026-01-01', NULL),   -- A: 행사팀
  (2, 4, '주소속', '2026-01-01', NULL),   -- B: 정산팀
  (3, 2, '주소속', '2026-01-01', NULL);   -- C: 기획과 과장

-- [추가] 참여 명단 (ADR 010). 프로젝트 1: A가 PM, B 팀원 / 프로젝트 2: A가 PM, C는 명단에만 있고 기록 없음
INSERT INTO project_members VALUES
  (1, 1, 'pm', '2026-11-15', NULL),
  (1, 2, 'member', '2026-11-15', NULL),
  (2, 1, 'pm', '2026-12-10', NULL),
  (2, 3, 'member', '2026-12-10', NULL);
