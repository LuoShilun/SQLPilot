# california_schools 数据库字典

来源为本机配置的只读数据库目录。此字典只描述开放的表、字段和关系。

## Domain vocabulary

School directory and status: schools. SAT reporting: satscores. Free or reduced-price meal reporting (FRPM): frpm.

## frpm

字段：CDSCode (TEXT), Academic Year (TEXT), County Code (TEXT), District Code (INTEGER), School Code (TEXT), County Name (TEXT), District Name (TEXT), School Name (TEXT), District Type (TEXT), School Type (TEXT), Educational Option Type (TEXT), NSLP Provision Status (TEXT), Charter School (Y/N) (INTEGER), Charter School Number (TEXT), Charter Funding Type (TEXT), IRC (INTEGER), Low Grade (TEXT), High Grade (TEXT), Enrollment (K-12) (REAL), Free Meal Count (K-12) (REAL), Percent (%) Eligible Free (K-12) (REAL), FRPM Count (K-12) (REAL), Percent (%) Eligible FRPM (K-12) (REAL), Enrollment (Ages 5-17) (REAL), Free Meal Count (Ages 5-17) (REAL), Percent (%) Eligible Free (Ages 5-17) (REAL), FRPM Count (Ages 5-17) (REAL), Percent (%) Eligible FRPM (Ages 5-17) (REAL), 2013-14 CALPADS Fall 1 Certification Status (INTEGER)。

主键：CDSCode。

frpm.CDSCode → schools.CDSCode（已验证外键）。

## satscores

字段：cds (TEXT), rtype (TEXT), sname (TEXT), dname (TEXT), cname (TEXT), enroll12 (INTEGER), NumTstTakr (INTEGER), AvgScrRead (INTEGER), AvgScrMath (INTEGER), AvgScrWrite (INTEGER), NumGE1500 (INTEGER)。

主键：cds。

satscores.cds → schools.CDSCode（已验证外键）。

## schools

字段：CDSCode (TEXT), NCESDist (TEXT), NCESSchool (TEXT), StatusType (TEXT), County (TEXT), District (TEXT), School (TEXT), Street (TEXT), StreetAbr (TEXT), City (TEXT), Zip (TEXT), State (TEXT), MailStreet (TEXT), MailStrAbr (TEXT), MailCity (TEXT), MailZip (TEXT), MailState (TEXT), Phone (TEXT), Ext (TEXT), Website (TEXT), OpenDate (DATE), ClosedDate (DATE), Charter (INTEGER), CharterNum (TEXT), FundingType (TEXT), DOC (TEXT), DOCType (TEXT), SOC (TEXT), SOCType (TEXT), EdOpsCode (TEXT), EdOpsName (TEXT), EILCode (TEXT), EILName (TEXT), GSoffered (TEXT), GSserved (TEXT), Virtual (TEXT), Magnet (INTEGER), Latitude (REAL), Longitude (REAL), AdmFName1 (TEXT), AdmLName1 (TEXT), AdmEmail1 (TEXT), AdmFName2 (TEXT), AdmLName2 (TEXT), AdmEmail2 (TEXT), AdmFName3 (TEXT), AdmLName3 (TEXT), AdmEmail3 (TEXT), LastUpdate (DATE)。

主键：CDSCode。
