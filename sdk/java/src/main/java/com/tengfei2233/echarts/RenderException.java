package com.tengfei2233.echarts;

/** 原生渲染异常。错误码与通用 C ABI 保持一致。 */
public final class RenderException extends RuntimeException {
    private static final long serialVersionUID = 1L;
    private final int code;

    /** JNI 异常消息由十进制错误码、分隔符、详细错误组成。 */
    public RenderException(String message) {
        super(message);
        this.code = Integer.parseInt(message.substring(0, message.indexOf(':')));
    }

    /** 1 参数，2 脚本，3 超时，4 队列满，5 已关闭，6 位图，7 内部错误。 */
    public int getCode() { return code; }
}
