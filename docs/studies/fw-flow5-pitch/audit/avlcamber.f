C     Camber slope exactly as AVL 3.52 takes it from an AFILE: the calls of
C     ainput.f lines 862-903, then amake.f lines 517-520. Reads the file name,
C     then the number of x values, then the values. Writes x and slope.
      PROGRAM AVLCAMBER
      PARAMETER (IBX=300)
      CHARACTER*200 FNAME
      CHARACTER*80 CNAME
      REAL XB(IBX),YB(IBX),XIN(IBX),YIN(IBX),TIN(IBX)
      REAL XA(IBX),SA(IBX)
      READ(*,'(A)') FNAME
      CALL READBL(FNAME,IBX,1,XB,YB,NB,NBL,CNAME,A,B,C,D)
      NIN = 50
      CALL GETCAM(XB,YB,NB,XIN,YIN,TIN,NIN,.TRUE.)
      DO I = 1, NIN
        XF = FLOAT(I-1)/FLOAT(NIN-1)
        XA(I) = XIN(1) + XF*(XIN(NIN)-XIN(1))
        CALL AKIMA(XIN,YIN,NIN,XA(I),DUMMY,SA(I))
      ENDDO
      CALL NRMLIZ(NIN,XA)
      READ(*,*) M
      DO I = 1, M
        READ(*,*) X
        CALL AKIMA(XA,SA,NIN,X,S,DUMMY)
        WRITE(*,*) X, S
      ENDDO
      END
