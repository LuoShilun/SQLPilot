# formula_1 数据库字典

来源为本机配置的只读数据库目录。此字典只描述开放的表、字段和关系。

## Domain vocabulary

Grand Prix events: races. Tracks: circuits. Race finish and points: results. Starting order: qualifying. Championship points tables: driverStandings and constructorStandings. Timing: lapTimes and pitStops.

## circuits

字段：circuitId (INTEGER), circuitRef (TEXT), name (TEXT), location (TEXT), country (TEXT), lat (REAL), lng (REAL), alt (INTEGER), url (TEXT)。

主键：circuitId。

## constructorResults

字段：constructorResultsId (INTEGER), raceId (INTEGER), constructorId (INTEGER), points (REAL), status (TEXT)。

主键：constructorResultsId。

constructorResults.constructorId → constructors.constructorId（已验证外键）。

constructorResults.raceId → races.raceId（已验证外键）。

## constructorStandings

字段：constructorStandingsId (INTEGER), raceId (INTEGER), constructorId (INTEGER), points (REAL), position (INTEGER), positionText (TEXT), wins (INTEGER)。

主键：constructorStandingsId。

constructorStandings.constructorId → constructors.constructorId（已验证外键）。

constructorStandings.raceId → races.raceId（已验证外键）。

## constructors

字段：constructorId (INTEGER), constructorRef (TEXT), name (TEXT), nationality (TEXT), url (TEXT)。

主键：constructorId。

## driverStandings

字段：driverStandingsId (INTEGER), raceId (INTEGER), driverId (INTEGER), points (REAL), position (INTEGER), positionText (TEXT), wins (INTEGER)。

主键：driverStandingsId。

driverStandings.driverId → drivers.driverId（已验证外键）。

driverStandings.raceId → races.raceId（已验证外键）。

## drivers

字段：driverId (INTEGER), driverRef (TEXT), number (INTEGER), code (TEXT), forename (TEXT), surname (TEXT), dob (DATE), nationality (TEXT), url (TEXT)。

主键：driverId。

## lapTimes

字段：raceId (INTEGER), driverId (INTEGER), lap (INTEGER), position (INTEGER), time (TEXT), milliseconds (INTEGER)。

主键：raceId, driverId, lap。

lapTimes.driverId → drivers.driverId（已验证外键）。

lapTimes.raceId → races.raceId（已验证外键）。

## pitStops

字段：raceId (INTEGER), driverId (INTEGER), stop (INTEGER), lap (INTEGER), time (TEXT), duration (TEXT), milliseconds (INTEGER)。

主键：raceId, driverId, stop。

pitStops.driverId → drivers.driverId（已验证外键）。

pitStops.raceId → races.raceId（已验证外键）。

## qualifying

字段：qualifyId (INTEGER), raceId (INTEGER), driverId (INTEGER), constructorId (INTEGER), number (INTEGER), position (INTEGER), q1 (TEXT), q2 (TEXT), q3 (TEXT)。

主键：qualifyId。

qualifying.constructorId → constructors.constructorId（已验证外键）。

qualifying.driverId → drivers.driverId（已验证外键）。

qualifying.raceId → races.raceId（已验证外键）。

## races

字段：raceId (INTEGER), year (INTEGER), round (INTEGER), circuitId (INTEGER), name (TEXT), date (DATE), time (TEXT), url (TEXT)。

主键：raceId。

races.circuitId → circuits.circuitId（已验证外键）。

races.year → seasons.year（已验证外键）。

## results

字段：resultId (INTEGER), raceId (INTEGER), driverId (INTEGER), constructorId (INTEGER), number (INTEGER), grid (INTEGER), position (INTEGER), positionText (TEXT), positionOrder (INTEGER), points (REAL), laps (INTEGER), time (TEXT), milliseconds (INTEGER), fastestLap (INTEGER), rank (INTEGER), fastestLapTime (TEXT), fastestLapSpeed (TEXT), statusId (INTEGER)。

主键：resultId。

results.statusId → status.statusId（已验证外键）。

results.constructorId → constructors.constructorId（已验证外键）。

results.driverId → drivers.driverId（已验证外键）。

results.raceId → races.raceId（已验证外键）。

## seasons

字段：year (INTEGER), url (TEXT)。

主键：year。

## status

字段：statusId (INTEGER), status (TEXT)。

主键：statusId。
