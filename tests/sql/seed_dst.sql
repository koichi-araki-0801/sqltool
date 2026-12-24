-- 環境変数 SQLTOOL_DIR（mdf/ldf の置き場所）が要る。tests/conftest.py が設定する。
USE master;
GO
IF DB_ID(N'SqltoolA') IS NOT NULL BEGIN ALTER DATABASE SqltoolA SET SINGLE_USER WITH ROLLBACK IMMEDIATE; DROP DATABASE SqltoolA; END
IF DB_ID(N'SqltoolB') IS NOT NULL BEGIN ALTER DATABASE SqltoolB SET SINGLE_USER WITH ROLLBACK IMMEDIATE; DROP DATABASE SqltoolB; END
IF DB_ID(N'SqltoolEmpty') IS NOT NULL BEGIN ALTER DATABASE SqltoolEmpty SET SINGLE_USER WITH ROLLBACK IMMEDIATE; DROP DATABASE SqltoolEmpty; END
CREATE DATABASE SqltoolA ON (NAME = SqltoolA, FILENAME = N'$(SQLTOOL_DIR)\SqltoolA.mdf') LOG ON (NAME = SqltoolA_log, FILENAME = N'$(SQLTOOL_DIR)\SqltoolA_log.ldf');
CREATE DATABASE SqltoolB ON (NAME = SqltoolB, FILENAME = N'$(SQLTOOL_DIR)\SqltoolB.mdf') LOG ON (NAME = SqltoolB_log, FILENAME = N'$(SQLTOOL_DIR)\SqltoolB_log.ldf');
CREATE DATABASE SqltoolEmpty ON (NAME = SqltoolEmpty, FILENAME = N'$(SQLTOOL_DIR)\SqltoolEmpty.mdf') LOG ON (NAME = SqltoolEmpty_log, FILENAME = N'$(SQLTOOL_DIR)\SqltoolEmpty_log.ldf');
GO
USE SqltoolA;
GO
CREATE TABLE dbo.Fee (
    FeeId int IDENTITY(1,1) NOT NULL CONSTRAINT PK_Fee PRIMARY KEY,
    Amount decimal(12,2) NOT NULL CONSTRAINT DF_Fee_Amount DEFAULT 0,
    Note nvarchar(200) NULL
);
CREATE NONCLUSTERED INDEX IX_Fee_Amount ON dbo.Fee(Amount);
SET IDENTITY_INSERT dbo.Fee ON;
INSERT INTO dbo.Fee (FeeId, Amount, Note) VALUES (1, 100, N'a'), (2, 200, N'b'), (3, 300, N'c');
SET IDENTITY_INSERT dbo.Fee OFF;
CREATE TABLE dbo.Fee_Detail (
    DetailId int NOT NULL PRIMARY KEY,
    FeeId int NOT NULL CONSTRAINT FK_FeeDetail_Fee FOREIGN KEY REFERENCES dbo.Fee(FeeId)
);
CREATE TABLE dbo.Price (
    PriceId int NOT NULL PRIMARY KEY,
    Name nvarchar(50) NOT NULL
);
CREATE TABLE dbo.Log_T (Id int NOT NULL PRIMARY KEY, Msg nvarchar(100) NULL);
GO
CREATE TRIGGER dbo.tr_Log_T ON dbo.Log_T AFTER INSERT AS BEGIN SET NOCOUNT ON; END;
GO
CREATE TABLE dbo.顧客 (顧客ID int NOT NULL PRIMARY KEY, 氏名 nvarchar(50) NOT NULL);
CREATE ROLE role_read;
GO
-- ビューのデータ入替の試験。sqltool_viewonly はビューにだけ権限がある（裏の表には無い）
CREATE TABLE dbo.Memo (MemoId int NOT NULL PRIMARY KEY, Body nvarchar(50) NOT NULL, BodyLen AS LEN(Body), Ver rowversion);
INSERT INTO dbo.Memo (MemoId, Body) VALUES (99, N'古い');
GO
CREATE VIEW dbo.v_Memo AS SELECT * FROM dbo.Memo;
GO
CREATE VIEW dbo.v_FeeAll AS SELECT * FROM dbo.Fee;
GO
CREATE USER sqltool_viewonly WITHOUT LOGIN;
GRANT SELECT, INSERT, DELETE ON dbo.v_Memo TO sqltool_viewonly;
GRANT SELECT, INSERT, DELETE ON dbo.v_FeeAll TO sqltool_viewonly;
GO
