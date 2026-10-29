#include "tinyml.h"
#include "tinyml_model.h"
#include <Arduino.h>
#include <math.h>
#if TINYML_MODEL_AVAILABLE || defined(TINYML_FORCE_COMPILE)
#include <tensorflow/lite/micro/micro_interpreter.h>
#include <tensorflow/lite/micro/micro_error_reporter.h>
#include <tensorflow/lite/micro/micro_mutable_op_resolver.h>
#include <tensorflow/lite/schema/schema_generated.h>
#endif
struct Sample { float temp, hum, light; uint8_t pir, valid; };
RTC_DATA_ATTR static Sample window[10];
RTC_DATA_ATTR static uint8_t count=0, next=0;
#if TINYML_MODEL_AVAILABLE || defined(TINYML_FORCE_COMPILE)
static uint8_t arena[TINYML_ARENA_SIZE] __attribute__((aligned(16)));
static tflite::MicroInterpreter *interpreter=nullptr;
static bool setup_model() {
  if (interpreter) return true;
#ifdef TINYML_FORCE_COMPILE
  volatile unsigned int model_length=g_tinyml_model_len;
  if (!model_length) return false;
#else
  if (!g_tinyml_model_len) return false;
#endif
  const tflite::Model *model=tflite::GetModel(g_tinyml_model);
  if (model->version()!=TFLITE_SCHEMA_VERSION) return false;
  static tflite::MicroMutableOpResolver<6> resolver;
  if (resolver.AddFullyConnected()!=kTfLiteOk || resolver.AddRelu()!=kTfLiteOk || resolver.AddSoftmax()!=kTfLiteOk || resolver.AddQuantize()!=kTfLiteOk || resolver.AddDequantize()!=kTfLiteOk || resolver.AddReshape()!=kTfLiteOk) return false;
  static tflite::MicroErrorReporter reporter;
  static tflite::MicroInterpreter instance(model,resolver,arena,sizeof(arena), &reporter);
  if (instance.AllocateTensors()!=kTfLiteOk) return false;
  interpreter=&instance; return true;
}
static bool write_input(TfLiteTensor *t,int i,float x) {
  if (t->type==kTfLiteFloat32) t->data.f[i]=x;
  else if (t->type==kTfLiteInt8 && t->params.scale>0) { long q=lroundf(x/t->params.scale)+t->params.zero_point; t->data.int8[i]=(int8_t)constrain(q,-128L,127L); }
  else return false;
  return true;
}
static float output_value(TfLiteTensor *t,int i) {
  if (t->type==kTfLiteFloat32) return t->data.f[i];
  if (t->type==kTfLiteInt8 && t->params.scale>0) return (t->data.int8[i]-t->params.zero_point)*t->params.scale;
  return NAN;
}
#endif
void tinyml_sample(TelemetryPacket &p) {
  window[next]={p.temperature,p.humidity,p.light_raw/4095.0f,p.pir,(uint8_t)((p.flags&(TF_TEMP_VALID|TF_LIGHT_VALID))==(TF_TEMP_VALID|TF_LIGHT_VALID))};
  next=(next+1)%10; if(count<10) ++count; p.tinyml_prediction=TINYML_NONE;
#if TINYML_MODEL_AVAILABLE || defined(TINYML_FORCE_COMPILE)
  if(count<10) return;
  float t=0,h=0,l=0,l2=0,pir=0,first=0,last=0; int n=0;
  for(int i=0;i<10;++i) { const Sample &s=window[(next+i)%10]; if(!s.valid) continue; if(!n) first=s.temp; last=s.temp; ++n; t+=s.temp; h+=s.hum; l+=s.light; l2+=s.light*s.light; pir+=s.pir; }
  if(n<5 || !setup_model()) return;
  float f[6]={t/n,h/n,l/n,sqrtf(fmaxf(0,l2/n-(l/n)*(l/n))),pir/n,(last-first)/(n-1)};
  TfLiteTensor *input=interpreter->input(0), *output=interpreter->output(0);
  if(input->bytes<6*(input->type==kTfLiteFloat32?sizeof(float):1) || output->bytes<2*(output->type==kTfLiteFloat32?sizeof(float):1)) return;
  for(int i=0;i<6;++i) if(g_feature_std[i]==0 || !write_input(input,i,(f[i]-g_feature_mean[i])/g_feature_std[i])) return;
  uint32_t start=micros(); if(interpreter->Invoke()!=kTfLiteOk) return; uint32_t elapsed=micros()-start;
  float a=output_value(output,0),b=output_value(output,1); if(!isfinite(a)||!isfinite(b)) return;
  p.tinyml_confidence=fmaxf(a,b); p.tinyml_prediction=p.tinyml_confidence<0.6f?TINYML_UNCERTAIN:(b>a?TINYML_ACTIVE:TINYML_IDLE); p.flags|=TF_TINYML_VALID;
  Serial.printf("[tinyml] label=%s conf=%.2f t=%luus arena=%uB\n",p.tinyml_prediction==TINYML_ACTIVE?"ACTIVE":p.tinyml_prediction==TINYML_IDLE?"IDLE":"UNCERTAIN",p.tinyml_confidence,(unsigned long)elapsed,(unsigned)interpreter->arena_used_bytes());
#endif
}
