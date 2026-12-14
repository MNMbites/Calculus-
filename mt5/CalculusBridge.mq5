#property strict
#property version "1.20"
input string Endpoint="";
input string BridgeToken="";
input int PublishSeconds=60;
int OnInit(){if(StringFind(Endpoint,"https://")!=0 || StringLen(BridgeToken)<24){Print("Configure HTTPS endpoint and private token");return INIT_PARAMETERS_INCORRECT;} EventSetTimer(MathMax(15,PublishSeconds));return INIT_SUCCEEDED;}
void OnDeinit(const int reason){EventKillTimer();}
string Rows(ENUM_TIMEFRAMES tf){
 MqlRates rates[]; ArraySetAsSeries(rates,false);
 if(CopyRates(_Symbol,tf,1,5,rates)!=5)return "";
 string s="[";
 for(int i=0;i<5;i++){if(i>0)s+=",";s+="{\"time\":"+IntegerToString((long)rates[i].time)+",\"close\":"+DoubleToString(rates[i].close,_Digits)+"}";}
 return s+"]";
}
void OnTimer(){
 string a=Rows(PERIOD_M15),b=Rows(PERIOD_H1),c=Rows(PERIOD_H4);
 if(a==""||b==""||c==""){Print("Waiting for candle history");return;}
 string body="{\"15\":"+a+",\"60\":"+b+",\"240\":"+c+"}";
 char data[],result[];string headers;
 StringToCharArray(body,data,0,WHOLE_ARRAY,CP_UTF8);ArrayResize(data,ArraySize(data)-1);
 ResetLastError();
 int status=WebRequest("POST",Endpoint,"Content-Type: application/json\r\nAuthorization: Bearer "+BridgeToken+"\r\n",10000,data,result,headers);
 Print("Calculus bridge HTTP ",status," error ",GetLastError());
}
