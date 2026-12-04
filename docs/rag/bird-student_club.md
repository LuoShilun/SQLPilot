# student_club 数据库字典

来源为本机配置的只读数据库目录。此字典只描述开放的表、字段和关系。

## Domain vocabulary

Members: member. Events: event. Participation records: attendance. Budgets, expenses and income have separate tables and distinct reporting grains.

## attendance

字段：link_to_event (TEXT), link_to_member (TEXT)。

主键：link_to_event, link_to_member。

attendance.link_to_member → member.member_id（已验证外键）。

attendance.link_to_event → event.event_id（已验证外键）。

## budget

字段：budget_id (TEXT), category (TEXT), spent (REAL), remaining (REAL), amount (INTEGER), event_status (TEXT), link_to_event (TEXT)。

主键：budget_id。

budget.link_to_event → event.event_id（已验证外键）。

## event

字段：event_id (TEXT), event_name (TEXT), event_date (TEXT), type (TEXT), notes (TEXT), location (TEXT), status (TEXT)。

主键：event_id。

## expense

字段：expense_id (TEXT), expense_description (TEXT), expense_date (TEXT), cost (REAL), approved (TEXT), link_to_member (TEXT), link_to_budget (TEXT)。

主键：expense_id。

expense.link_to_member → member.member_id（已验证外键）。

expense.link_to_budget → budget.budget_id（已验证外键）。

## income

字段：income_id (TEXT), date_received (TEXT), amount (INTEGER), source (TEXT), notes (TEXT), link_to_member (TEXT)。

主键：income_id。

income.link_to_member → member.member_id（已验证外键）。

## major

字段：major_id (TEXT), major_name (TEXT), department (TEXT), college (TEXT)。

主键：major_id。

## member

字段：member_id (TEXT), first_name (TEXT), last_name (TEXT), email (TEXT), position (TEXT), t_shirt_size (TEXT), phone (TEXT), zip (INTEGER), link_to_major (TEXT)。

主键：member_id。

member.zip → zip_code.zip_code（已验证外键）。

member.link_to_major → major.major_id（已验证外键）。

## zip_code

字段：zip_code (INTEGER), type (TEXT), city (TEXT), county (TEXT), state (TEXT), short_state (TEXT)。

主键：zip_code。
