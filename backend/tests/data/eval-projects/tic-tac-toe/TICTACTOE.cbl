       IDENTIFICATION DIVISION.
       PROGRAM-ID. TICTACTOE.
      *----------------------------------------------------------------
      * Minimal Tic-Tac-Toe board check for converter evaluation (#197).
      * Fixed board; reports whether X owns the left column.
      *----------------------------------------------------------------
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-C1               PIC X VALUE "X".
       01  WS-C2               PIC X VALUE "O".
       01  WS-C3               PIC X VALUE " ".
       01  WS-C4               PIC X VALUE "O".
       01  WS-C5               PIC X VALUE "X".
       01  WS-C6               PIC X VALUE " ".
       01  WS-C7               PIC X VALUE "X".
       01  WS-C8               PIC X VALUE "O".
       01  WS-C9               PIC X VALUE " ".
       01  WS-X-WINS           PIC X VALUE "N".
       PROCEDURE DIVISION.
       MAIN-LOGIC.
           DISPLAY "BOARD-ROW-1 " WS-C1 WS-C2 WS-C3
           DISPLAY "BOARD-ROW-2 " WS-C4 WS-C5 WS-C6
           DISPLAY "BOARD-ROW-3 " WS-C7 WS-C8 WS-C9
           IF WS-C1 = "X" AND WS-C4 = "X" AND WS-C7 = "X"
               MOVE "Y" TO WS-X-WINS
           END-IF
           DISPLAY "X-WINS=" WS-X-WINS
           STOP RUN.
