       IDENTIFICATION DIVISION.
       PROGRAM-ID. AUDITRPT.
      *----------------------------------------------------------------
      * AUDITRPT - monthly compliance & exposure audit summary.
      *----------------------------------------------------------------
       ENVIRONMENT DIVISION.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-A                    PIC X(10) VALUE "BANK AUDIT".
       01  WS-B                    PIC X(9) VALUE "OCT CLOSE".
       01  WS-TITLE                PIC X(25) VALUE SPACES.
       01  WS-FLAGGED-COUNT        PIC 9(3) VALUE 2.
       01  WS-EXPOSURE             PIC 9(7)V99 VALUE 12500.50.
       01  WS-EXPOSURE-OUT         PIC Z,ZZZ,ZZ9.99.

       PROCEDURE DIVISION.
       MAIN-LOGIC.
           STRING WS-A " - " WS-B DELIMITED BY SIZE INTO WS-TITLE.
           DISPLAY WS-TITLE
           MOVE WS-EXPOSURE TO WS-EXPOSURE-OUT
           DISPLAY "FLAGGED ACCOUNTS: " WS-FLAGGED-COUNT
           DISPLAY "TOTAL EXPOSURE:   " WS-EXPOSURE-OUT
           STOP RUN.
