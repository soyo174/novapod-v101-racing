// Append after the exact generated submission with SB_NO_MAIN, including the actual phase switch.
int main(int argc,char** argv) {
    using namespace sb;
    if (argc!=2 || !NET.load(NN_WEIGHTS) || NET.ni>1024 || NET.np!=30) return 1;
    auto* in=std::fopen(argv[1],"rb");
    if (!in) return 2;
    alignas(64) float features[1024],scores[30],native[30];
    float oldValue,value,maxDelta=0,projectedError=0;
    int rows=0,changed=0;
    while (std::fread(features,sizeof(float),NET.ni,in)==size_t(NET.ni)) {
        if (std::fread(native,sizeof(float),30,in)!=30 || std::fread(&oldValue,sizeof(float),1,in)!=1) return 3;
        switchReadout(false);
        NET.forward(features,scores,&value);
        if (std::memcmp(scores,native,sizeof(scores)) || value!=oldValue) return 4;
        switchReadout(true);
        NET.forward(features,scores,&value);
        if (std::memcmp(scores,native,sizeof(scores))) return 5;
        double independent=NET.vb+double(NET.ae)*features[NET.ei];
        for (int i=0;i<NET.vh;++i) {
            auto a=double(NET.ap[2][i]);
            independent+=NET.v2[i]*std::max(a,.1*a);
        }
        maxDelta=std::max(maxDelta,std::abs(oldValue-value));
        projectedError=std::max(projectedError,float(std::abs(value-std::tanh(independent))));
        changed+=value!=oldValue;
        switchReadout(false);
        NET.forward(features,scores,&value);
        if (std::memcmp(scores,native,sizeof(scores)) || value!=oldValue) return 6;
        ++rows;
    }
    if (!rows || !changed || projectedError>2e-6 || !std::feof(in)) return 7;
    std::printf("{\"states\":%d,\"policy_logits_checked\":%d,\"native_exact_before_and_after\":true,"
                "\"response_policy_exact\":true,\"changed_values\":%d,\"max_value_change\":%.9g,"
                "\"max_readout_error\":%.9g}\n",rows,rows*30,changed,maxDelta,projectedError);
}
