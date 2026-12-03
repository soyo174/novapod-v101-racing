// A long opening forecast can fill the fixed node pool. Copy only likely
// response branches into the existing spare arena, preserving the forecast.
bool detached;
int originalNodes, originalEdges;

void responseRoot(const int* rows,int nr) {
    if(UN<CN*.78 || PL->id<0) {
        phaseSize=UN;phaseEdges=KU;phaseCount=0;++phaseStamp;
        saveNode(0);
        return;
    }
    int nodes=1,edges=0;
    originalNodes=UN;originalEdges=KU;
    QU[0]=0;P2[0]=PL[0];P2[0].id=-1;
    for(int h=0;h<nodes&&nodes<12000;++h) {
        const N& old=PL[QU[h]];
        if(old.id<0||old.tm)continue;
        int width=old.k[1],length=old.k[0]*width;
        if(edges+length>KC/4)break;
        P2[h].id=edges;
        for(int index=0;index<length;++index) {
            int child=KD[old.id+index];
            bool keep=h>0;
            if(!h)for(int i=0;i<nr;++i)keep|=rows[i]==index/width;
            if(keep&&child>0&&(h==0||PL[child].n>1||PL[child].tm)&&nodes<12000) {
                QU[nodes]=child;
                P2[nodes]=PL[child];
                P2[nodes].id=-1;
                K2[edges+index]=nodes++;
            } else K2[edges+index]=-1;
        }
        edges+=length;
    }
    swap(PL,P2);swap(KD,K2);
    UN=nodes;KU=edges;detached=true;
}
