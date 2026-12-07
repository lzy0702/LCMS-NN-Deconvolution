import json,sys
def show(o,ind=0,maxlen=4000):
    if isinstance(o,dict):
        for k,v in o.items():
            if isinstance(v,(dict,list)):
                print(' '*ind+str(k)+':'); show(v,ind+2)
            else: print(' '*ind+str(k)+': '+str(v)[:maxlen])
    elif isinstance(o,list):
        for v in o:
            if isinstance(v,(dict,list)): print(' '*ind+'-'); show(v,ind+2)
            else: print(' '*ind+'- '+str(v)[:maxlen])
show(json.load(open(sys.argv[1])))
