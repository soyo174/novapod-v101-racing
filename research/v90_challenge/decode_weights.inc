static std::vector<U8> decodeWeights(const std::vector<U8>& encoded) {
    std::vector<U8> groups[8];
    size_t pos=0, cursor[8]{};
    auto read=[&](int n){
        U32 number=0;
        for(int j=0;j<n;++j)number|=U32(encoded.at(pos++))<<(8*j);
        return number;
    };
    for(auto& group:groups){
        int length=int(read(4)), span=int(read(2));
        group.reserve(length);
        if(!span){
            for(int i=0;i<length;++i)group.push_back(U8(read(1)));
            continue;
        }
        U16 freq[256]{}, starts[256]{};
        U8 symbol[4096];
        int sum=0;
        for(int i=0;i<span;++i){
            freq[i]=U16(read(2)); starts[i]=U16(sum);
            std::fill_n(symbol+sum,freq[i],U8(i));
            sum+=freq[i];
        }
        U32 state=read(4);
        for(int i=0;i<length;++i){
            U32 slot=state&4095, value=symbol[slot];
            group.push_back(U8(value));
            state=freq[value]*(state>>12)+slot-starts[value];
            while(state<(1u<<23))state=(state<<8)|read(1);
        }
    }
    std::vector<U8> raw;
    raw.reserve(160000);
    auto take=[&](int id,int n){
        auto it=groups[id].begin()+cursor[id];
        raw.insert(raw.end(),it,it+n);
        cursor[id]+=n;
    };
    auto floats=[&](int n){for(int i=0;i<n;++i)for(int j=0;j<4;++j)take(j,1);};
    auto matrix=[&](int count,int group){
        for(int i=0;i<count;i+=32){take(4,1);take(5,1);take(group,std::min(32,count-i));}
    };
    floats(416);matrix(160*208,7);floats(160);
    for(int block=0;block<2;++block){
        matrix(104*160,6);floats(104);
        matrix(104*160,6);floats(104);
        matrix(160*104,6);floats(160);
    }
    matrix(32*160,6);floats(66);
    matrix(32*160,7);floats(32);
    return raw;
}
