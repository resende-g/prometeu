#import <Foundation/Foundation.h>

NS_ASSUME_NONNULL_BEGIN

/// O Python embutido. Tudo roda numa thread só dele, uma chamada de cada vez.
@interface PonteMotor : NSObject

/// Executa `prometeu.movel.chamar(nome, argumento)` e devolve o JSON da resposta.
+ (void)chamar:(NSString *)nome
             argumento:(NSString *)argumento
     completionHandler:(void (^)(NSString *resposta))resposta;

/// O que fazer quando a interface pede outra pasta. Chamado na thread principal.
+ (void)aoPedirPasta:(void (^)(void))bloco;

/// Endereço da função C que o Python chama para pedir outra pasta.
@property(class, nonatomic, readonly) uint64_t enderecoDoPedidoDePasta;

@end

NS_ASSUME_NONNULL_END
