; SPDX-License-Identifier: Apache-2.0
; Width, field boundaries and opcodes are instantiated by check.py.
(set-logic QF_BV)
(declare-const delta (_ BitVec 64))
(declare-const pc (_ BitVec 64))
(declare-const value (_ BitVec 64))
(declare-const rt (_ BitVec 5))
(declare-const nonzero (_ BitVec 1))
; For compare branches selector bit 5 distinguishes X from W.
(declare-const selector (_ BitVec 6))
(define-fun bit-test () Bool BIT_TEST)
(define-fun high () (_ BitVec 1) ((_ extract 5 5) selector))
(define-fun aligned () Bool (= ((_ extract 1 0) delta) #b00))
(define-fun q () (_ BitVec 64) (bvsdiv delta (_ bv4 64)))
(define-fun fits () Bool (and (bvsle LOW q) (bvslt q HIGH)))
(define-fun accepted () Bool (and aligned fits))
; Independent byte-range check by truncation and sign extension.
(define-fun legal () Bool (and aligned (= delta ((_ sign_extend EXT) ((_ extract TOP 0) delta)))))
(define-fun field () (_ BitVec 32) ((_ zero_extend PAD) ((_ extract LAST 0) q)))
(define-fun op () (_ BitVec 32) (concat high BASE nonzero #x000000))
(define-fun lo () (_ BitVec 32)
  (ite bit-test (concat #x00 ((_ extract 4 0) selector) (_ bv0 19)) #x00000000))
(define-fun ins () (_ BitVec 32)
  (bvor op lo (bvshl field (_ bv5 32)) ((_ zero_extend 27) rt)))
; Independent decode of fixed opcode, polarity, register, and scaled signed displacement.
(define-fun decoded-bit () (_ BitVec 6) (concat ((_ extract 31 31) ins) ((_ extract 23 19) ins)))
(define-fun offset () (_ BitVec 64)
  ((_ sign_extend EXT) (concat ((_ extract END 5) ins) #b00)))
(define-fun data () (_ BitVec 64) (ite (= rt #b11111) (_ bv0 64) value))
(define-fun source-test () Bool
  (ite bit-test
       (not (= (bvand data (bvshl (_ bv1 64) ((_ zero_extend 58) selector))) (_ bv0 64)))
       (not (= (bvand data (ite (= high #b1) #xffffffffffffffff #x00000000ffffffff)) (_ bv0 64)))))
(define-fun read-rt () (_ BitVec 64)
  (ite (= ((_ extract 4 0) ins) #b11111) #x0000000000000000 value))
(define-fun decoded-test () Bool
  (ite bit-test
       (= ((_ extract 0 0) (bvlshr read-rt ((_ zero_extend 58) decoded-bit))) #b1)
       (ite (= ((_ extract 31 31) ins) #b1)
            (distinct read-rt (_ bv0 64)) (distinct ((_ extract 31 0) read-rt) #x00000000))))
(define-fun target () (_ BitVec 64)
  (bvadd pc (ite (= source-test (= nonzero #b1)) delta (_ bv4 64))))
(define-fun result () (_ BitVec 64)
  (bvadd pc (ite (= decoded-test (= ((_ extract 24 24) ins) #b1)) offset (_ bv4 64))))
(assert (or (distinct accepted legal)
    (and accepted (or
        (distinct ((_ extract 30 25) ins) EXPECTED)
        (distinct ((_ extract 4 0) ins) rt)
        (distinct ((_ extract 24 24) ins) nonzero)
        (distinct ((_ extract 31 31) ins) high)
        (and bit-test (distinct decoded-bit selector))
        (distinct delta offset)
        (distinct result target)))))
(check-sat)
