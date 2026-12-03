// Retain the exact work of the unforced forecaster. Only nodes originally in
// its tree need copying, and the root and shallow branches are shared often.
int phaseSize, phaseEdges, phaseCount, phaseStamp, touched[CN];
bool useCorrected[64];
M correctedCommand[64][2];

inline void saveNode(int x) {
    if (x>=phaseSize || touched[x]==phaseStamp) return;
    touched[x]=phaseStamp;
    QU[phaseCount++]=x;
    P2[x]=PL[x];
    const N& n=PL[x];
    if (n.id>=0) memcpy(K2+n.id,KD+n.id,n.k[0]*n.k[1]*sizeof(int));
}

void restoreForecast() {
    for (int i=0; i<phaseCount; ++i) {
        int x=QU[i];
        const N& n=P2[x];
        PL[x]=n;
        if (n.id>=0) memcpy(KD+n.id,K2+n.id,n.k[0]*n.k[1]*sizeof(int));
    }
    UN=phaseSize;
    KU=phaseEdges;
    phaseSize=0;
}

bool stepCorrected(const N& root,G& game,int row,int column) {
    M moves[4]={correctedCommand[row][0],correctedCommand[row][1]};
    da(root.g,root.o,1,column,moves+2);
    game=root.g;
    return game.step(moves);
}
