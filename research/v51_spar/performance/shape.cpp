int main(){
    using namespace sb;
    if(!NET.load(NN_WEIGHTS))return 1;
    printf("%d %d %d %d %d %d %d\n",NET.ni,NET.wi,NET.df,NET.nb,NET.np,NET.vh,NET.ei);
    for(int i=0;i<NET.nl;++i)printf("%d %d %d %d %d\n",i,NET.L[i].i,NET.L[i].n,NET.L[i].p,NET.L[i].m);
    printf("G/N %zu %zu\n",sizeof(G),sizeof(N));
}
