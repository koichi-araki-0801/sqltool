-- 環境変数 SQLTOOL_DIR（mdf/ldf の置き場所）が要る。tests/conftest.py が設定する。
USE master;
GO
IF DB_ID(N'SqltoolA') IS NOT NULL BEGIN ALTER DATABASE SqltoolA SET SINGLE_USER WITH ROLLBACK IMMEDIATE; DROP DATABASE SqltoolA; END
IF DB_ID(N'SqltoolB') IS NOT NULL BEGIN ALTER DATABASE SqltoolB SET SINGLE_USER WITH ROLLBACK IMMEDIATE; DROP DATABASE SqltoolB; END
CREATE DATABASE SqltoolA ON (NAME = SqltoolA, FILENAME = N'$(SQLTOOL_DIR)\SqltoolA.mdf') LOG ON (NAME = SqltoolA_log, FILENAME = N'$(SQLTOOL_DIR)\SqltoolA_log.ldf');
CREATE DATABASE SqltoolB ON (NAME = SqltoolB, FILENAME = N'$(SQLTOOL_DIR)\SqltoolB.mdf') LOG ON (NAME = SqltoolB_log, FILENAME = N'$(SQLTOOL_DIR)\SqltoolB_log.ldf');
GO
USE SqltoolA;
GO
CREATE TABLE dbo.Fee (
    FeeId int IDENTITY(1,1) NOT NULL CONSTRAINT PK_Fee PRIMARY KEY,
    Amount decimal(12,2) NOT NULL CONSTRAINT DF_Fee_Amount DEFAULT 0,
    Note nvarchar(200) NULL
);
CREATE NONCLUSTERED INDEX IX_Fee_Amount ON dbo.Fee(Amount);
GO
INSERT INTO dbo.Fee (Amount, Note) VALUES (100,N'a'),(200,N'b'),(300,N'c'),(400,N'd'),(500,N'e'),(600,N'f'),(700,N'g'),(800,N'h'),(900,N'i'),(1000,N'j');
CREATE TABLE dbo.Fee_Detail (
    DetailId int NOT NULL PRIMARY KEY,
    FeeId int NOT NULL CONSTRAINT FK_FeeDetail_Fee FOREIGN KEY REFERENCES dbo.Fee(FeeId)
);
CREATE TABLE dbo.Price (
    PriceId int NOT NULL PRIMARY KEY,
    Name nvarchar(50) NOT NULL,
    Rate decimal(9,4) NULL
);
INSERT INTO dbo.Price VALUES (1, N'標準', 0.1000), (2, N'特別', NULL);
CREATE TABLE dbo.FeeX (Id int NOT NULL PRIMARY KEY);
CREATE TABLE dbo.Log_T (Id int NOT NULL PRIMARY KEY, Msg nvarchar(100) NULL);
GO
CREATE TRIGGER dbo.tr_Log_T ON dbo.Log_T AFTER INSERT AS BEGIN SET NOCOUNT ON; END;
GO
CREATE TABLE dbo.顧客 (顧客ID int NOT NULL PRIMARY KEY, 氏名 nvarchar(50) NOT NULL);
INSERT INTO dbo.顧客 VALUES (1, N'山田'), (2, N'佐藤'), (3, N'鈴木');
GO
CREATE FUNCTION dbo.fn_Rate(@x decimal(12,2)) RETURNS decimal(12,2) AS BEGIN RETURN @x * 0.1; END;
GO
CREATE VIEW dbo.v_Fee AS SELECT FeeId, Amount FROM dbo.Fee;
GO
CREATE PROCEDURE dbo.usp_Fee AS SELECT FeeId, dbo.fn_Rate(Amount) AS Rate FROM dbo.v_Fee;
GO
CREATE ROLE role_read;
CREATE ROLE role_only_src;
GRANT SELECT ON dbo.v_Fee TO role_read;
GRANT EXECUTE ON dbo.usp_Fee TO role_only_src;
GO
-- ビューのデータ入替の試験（1 つの表をそのまま見せるビュー）
CREATE TABLE dbo.Memo (MemoId int NOT NULL PRIMARY KEY, Body nvarchar(50) NOT NULL, BodyLen AS LEN(Body), Ver rowversion);
INSERT INTO dbo.Memo (MemoId, Body) VALUES (1, N'あ'), (2, N'いい'), (3, N'ううう');
GO
CREATE VIEW dbo.v_Memo AS SELECT * FROM dbo.Memo;
GO
CREATE VIEW dbo.v_FeeAll AS SELECT * FROM dbo.Fee;
GO
CREATE VIEW dbo.v_顧客 AS SELECT * FROM dbo.顧客;
GO
USE SqltoolB;
GO
CREATE TABLE dbo.Item (ItemId int NOT NULL PRIMARY KEY);
INSERT INTO dbo.Item VALUES (1);
GO
