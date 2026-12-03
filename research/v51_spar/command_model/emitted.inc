    G ownView=observedBefore;
    exchangeTeams(ownView);
    memset(adjustedOwn,0,sizeof adjustedOwn);
    for(int j=0;j<columnCount;++j) {
        int action=PL->c[1][j].a;
        M* pair=actualOwn[action];
        da(observedBefore,PL->o,1,action,pair);
        M initial[2]={pair[0],pair[1]};
        po(ownView,pair,correctedCommand[previousFirst]);
        for(int k=0;k<2;++k) {
            const P& pod=ownView.pod[k];
            double a=py_atan2(initial[k].ty-pod.y,initial[k].tx-pod.x);
            double b=py_atan2(pair[k].ty-pod.y,pair[k].tx-pod.x);
            if(pod.a>=0){
                a=CL(sa(pod.ar,a),-MR,MR);
                b=CL(sa(pod.ar,b),-MR,MR);
            }
            adjustedOwn[action]|=FA(sa(a,b))>.0005;
        }
        if(adjustedOwn[action] && PL->id>=0)
            for(int i=0;i<nr;++i)KD[PL->id+rows[i]*columnCount+j]=-1;
    }
