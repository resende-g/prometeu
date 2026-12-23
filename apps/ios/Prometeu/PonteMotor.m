#import "PonteMotor.h"
#import <Python/Python.h>

static NSCondition *trava;
static NSMutableArray<void (^)(void)> *fila;
static void (^pedirPasta)(void);
static NSString *falhaAoIniciar;

static NSString *respostaDeFalha(NSString *mensagem) {
    NSDictionary *corpo = @{@"ok" : @NO, @"codigo" : @"MOBILE_FAILED", @"mensagem" : mensagem};
    NSData *dados = [NSJSONSerialization dataWithJSONObject:corpo options:0 error:nil];
    return [[NSString alloc] initWithData:dados encoding:NSUTF8StringEncoding];
}

/// O Python chama daqui, numa thread do servidor local.
static void aoPedirPasta(void) {
    dispatch_async(dispatch_get_main_queue(), ^{
      if (pedirPasta != nil) pedirPasta();
    });
}

/// Python isolado: só a biblioteca padrão e o Prometeu que vêm dentro do aplicativo.
static NSString *iniciarPython(void) {
    NSString *recursos = NSBundle.mainBundle.resourcePath;
    PyPreConfig pre;
    PyConfig config;
    PyPreConfig_InitIsolatedConfig(&pre);
    PyConfig_InitIsolatedConfig(&config);
    pre.utf8_mode = 1;
    config.use_system_logger = 1;
    config.write_bytecode = 0; // o aplicativo é assinado: nada pode ser gravado dentro dele
    config.install_signal_handlers = 0;

    PyStatus estado = Py_PreInitialize(&pre);
    if (!PyStatus_Exception(estado)) {
        NSString *casa = [recursos stringByAppendingPathComponent:@"python"];
        estado = PyConfig_SetBytesString(&config, &config.home, casa.fileSystemRepresentation);
    }
    if (!PyStatus_Exception(estado)) estado = Py_InitializeFromConfig(&config);
    PyConfig_Clear(&config);
    if (PyStatus_Exception(estado)) {
        return [NSString stringWithFormat:@"O motor do Prometeu não iniciou (%s).",
                                          estado.err_msg ?: "sem detalhe"];
    }
    // Só depois de iniciar: antes, o Python recalcula o sys.path e descarta o que foi posto nele.
    NSString *app = [recursos stringByAppendingPathComponent:@"app"];
    PyObject *caminho = PyUnicode_DecodeFSDefault(app.fileSystemRepresentation);
    PyObject *caminhos = PySys_GetObject("path"); // emprestado
    BOOL posto = caminho != NULL && caminhos != NULL && PyList_Insert(caminhos, 0, caminho) == 0;
    Py_XDECREF(caminho);
    if (!posto) PyErr_Clear();
    PyEval_SaveThread(); // solta a trava do Python para as threads do servidor
    return posto ? nil : @"O motor do Prometeu não foi encontrado no aplicativo.";
}

static NSString *executar(NSString *nome, NSString *argumento) {
    if (falhaAoIniciar != nil) return respostaDeFalha(falhaAoIniciar);
    NSString *saida = nil;
    PyGILState_STATE gil = PyGILState_Ensure();
    PyObject *modulo = PyImport_ImportModule("prometeu.movel");
    PyObject *resposta =
        modulo == NULL
            ? NULL
            : PyObject_CallMethod(modulo, "chamar", "ss", nome.UTF8String, argumento.UTF8String);
    const char *texto = resposta == NULL ? NULL : PyUnicode_AsUTF8(resposta);
    if (texto != NULL) saida = [NSString stringWithUTF8String:texto];
    if (PyErr_Occurred()) {
#if DEBUG
        PyErr_Print();
#else
        PyErr_Clear();
#endif
    }
    Py_XDECREF(resposta);
    Py_XDECREF(modulo);
    PyGILState_Release(gil);
    return saida ?: respostaDeFalha(@"O motor do Prometeu não respondeu.");
}

@implementation PonteMotor

+ (void)initialize {
    if (self != PonteMotor.class) return;
    trava = [NSCondition new];
    fila = [NSMutableArray new];
    NSThread *thread = [[NSThread alloc] initWithBlock:^{
      falhaAoIniciar = iniciarPython();
      while (YES) {
          @autoreleasepool {
              [trava lock];
              while (fila.count == 0) [trava wait];
              void (^tarefa)(void) = fila.firstObject;
              [fila removeObjectAtIndex:0];
              [trava unlock];
              tarefa();
          }
      }
    }];
    thread.name = @"prometeu.motor";
    thread.stackSize = 16 * 1024 * 1024; // a pilha padrão (512 KiB) é curta para o Python
    thread.qualityOfService = NSQualityOfServiceUserInitiated;
    [thread start];
}

+ (void)chamar:(NSString *)nome
             argumento:(NSString *)argumento
     completionHandler:(void (^)(NSString *))resposta {
    [trava lock];
    [fila addObject:^{
      resposta(executar(nome, argumento));
    }];
    [trava signal];
    [trava unlock];
}

+ (void)aoPedirPasta:(void (^)(void))bloco {
    pedirPasta = [bloco copy];
}

+ (uint64_t)enderecoDoPedidoDePasta {
    return (uint64_t)(uintptr_t)&aoPedirPasta;
}

@end
