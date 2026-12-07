package com.platformlab.common;

/** Lifecycle of a submitted need, the "order" in the Amazon analogy. */
public enum NeedStatus {
    /** Validated and handed to a supplier. */
    TASKED,
    /** Valid, but no supplier can take it right now. */
    UNFULFILLABLE,
    /** Supplier reported the product delivered. */
    FULFILLED
}
