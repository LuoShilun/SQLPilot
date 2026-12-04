# thrombosis_prediction 数据库字典

来源为本机配置的只读数据库目录。此字典只描述开放的表、字段和关系。

## Domain vocabulary

Patient demographics, laboratory records and examination records have separate tables. Use their declared patient keys and keep the visit or test grain when aggregating.

## Examination

字段：ID (INTEGER), Examination Date (DATE), aCL IgG (REAL), aCL IgM (REAL), ANA (INTEGER), ANA Pattern (TEXT), aCL IgA (INTEGER), Diagnosis (TEXT), KCT (TEXT), RVVT (TEXT), LAC (TEXT), Symptoms (TEXT), Thrombosis (INTEGER)。

Examination.ID → Patient.ID（已验证外键）。

## Laboratory

字段：ID (INTEGER), Date (DATE), GOT (INTEGER), GPT (INTEGER), LDH (INTEGER), ALP (INTEGER), TP (REAL), ALB (REAL), UA (REAL), UN (INTEGER), CRE (REAL), T-BIL (REAL), T-CHO (INTEGER), TG (INTEGER), CPK (INTEGER), GLU (INTEGER), WBC (REAL), RBC (REAL), HGB (REAL), HCT (REAL), PLT (INTEGER), PT (REAL), APTT (INTEGER), FG (REAL), PIC (INTEGER), TAT (INTEGER), TAT2 (INTEGER), U-PRO (TEXT), IGG (INTEGER), IGA (INTEGER), IGM (INTEGER), CRP (TEXT), RA (TEXT), RF (TEXT), C3 (INTEGER), C4 (INTEGER), RNP (TEXT), SM (TEXT), SC170 (TEXT), SSA (TEXT), SSB (TEXT), CENTROMEA (TEXT), DNA (TEXT), DNA-II (INTEGER)。

主键：ID, Date。

Laboratory.ID → Patient.ID（已验证外键）。

## Patient

字段：ID (INTEGER), SEX (TEXT), Birthday (DATE), Description (DATE), First Date (DATE), Admission (TEXT), Diagnosis (TEXT)。

主键：ID。
